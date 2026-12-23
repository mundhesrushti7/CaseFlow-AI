"""Tests for the claim sub-resource endpoints and deletion behaviour."""

import uuid
from decimal import Decimal
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AgentExecution,
    Approval,
    Claim,
    ClaimEvent,
    ClaimHistory,
    ClaimSnapshot,
    CostRecord,
    Document,
)


async def _seed_children(session: AsyncSession, claim_id: str) -> None:
    # Convert the JSON string id to a UUID for the ORM columns.
    claim_uuid = uuid.UUID(claim_id)
    session.add_all(
        [
            Document(
                claim_id=claim_uuid,
                file_name="invoice.pdf",
                file_type="application/pdf",
                file_path="/uploads/invoice.pdf",
                file_size=2048,
                document_type="invoice",
            ),
            ClaimHistory(
                claim_id=claim_uuid,
                previous_status=None,
                new_status="submitted",
                changed_by="system",
            ),
            ClaimEvent(
                claim_id=claim_uuid,
                event_type="claim_submitted",
                description="created",
                event_data={"channel": "web"},
            ),
            AgentExecution(
                claim_id=claim_uuid,
                agent_name="intake_agent",
                execution_status="success",
            ),
            Approval(claim_id=claim_uuid, reviewer_name="Reviewer", decision="approved"),
            ClaimSnapshot(claim_id=claim_uuid, snapshot_data={"status": "submitted"}),
            CostRecord(
                claim_id=claim_uuid,
                agent_name="intake_agent",
                model_name="gpt-test",
                input_tokens=5,
                output_tokens=7,
                total_tokens=12,
                estimated_cost=Decimal("0.000010"),
            ),
        ]
    )
    await session.commit()


async def test_related_endpoints_return_seeded_records(
    client: AsyncClient, session: AsyncSession, make_claim
) -> None:
    claim = await make_claim()
    await _seed_children(session, claim["id"])

    docs = await client.get(f"/api/v1/claims/{claim['id']}/documents")
    assert docs.status_code == 200
    assert docs.json()["total"] == 1
    assert docs.json()["items"][0]["file_name"] == "invoice.pdf"

    history = await client.get(f"/api/v1/claims/{claim['id']}/history")
    assert history.json()["total"] == 1

    events = await client.get(f"/api/v1/claims/{claim['id']}/events")
    assert events.json()["items"][0]["event_data"] == {"channel": "web"}

    executions = await client.get(f"/api/v1/claims/{claim['id']}/agent-executions")
    assert executions.json()["total"] == 1

    approvals = await client.get(f"/api/v1/claims/{claim['id']}/approvals")
    assert approvals.json()["items"][0]["decision"] == "approved"

    snapshots = await client.get(f"/api/v1/claims/{claim['id']}/snapshots")
    assert snapshots.json()["total"] == 1

    costs = await client.get(f"/api/v1/claims/{claim['id']}/cost-records")
    assert costs.json()["total"] == 1


async def test_related_endpoints_empty_for_new_claim(
    client: AsyncClient, make_claim
) -> None:
    claim = await make_claim()

    response = await client.get(f"/api/v1/claims/{claim['id']}/documents")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 0
    assert body["items"] == []


async def test_related_endpoints_404_for_unknown_claim(client: AsyncClient) -> None:
    response = await client.get(f"/api/v1/claims/{uuid4()}/history")
    assert response.status_code == 404


async def test_soft_delete_preserves_audit_records(
    client: AsyncClient, session: AsyncSession, make_claim
) -> None:
    claim = await make_claim()
    await _seed_children(session, claim["id"])

    # Deleting a claim archives it rather than removing it.
    assert (await client.delete(f"/api/v1/claims/{claim['id']}")).status_code == 204

    # It disappears from the default single-claim and list views.
    assert (await client.get(f"/api/v1/claims/{claim['id']}")).status_code == 404
    default_list = await client.get("/api/v1/claims")
    assert claim["id"] not in [c["id"] for c in default_list.json()["items"]]

    # But it is still reachable through the archive view.
    archived = await client.get("/api/v1/claims", params={"include_deleted": True})
    assert claim["id"] in [c["id"] for c in archived.json()["items"]]

    # Every audit record remains readable after the soft delete.
    for path, expected in (
        ("documents", 1),
        ("history", 1),
        ("events", 1),
        ("agent-executions", 1),
        ("approvals", 1),
        ("snapshots", 1),
        ("cost-records", 1),
    ):
        response = await client.get(f"/api/v1/claims/{claim['id']}/{path}")
        assert response.status_code == 200, path
        assert response.json()["total"] == expected, path

    # The rows are still physically present in the database.
    claim_uuid = uuid.UUID(claim["id"])
    stored = await session.scalar(
        select(func.count())
        .select_from(ClaimEvent)
        .where(ClaimEvent.claim_id == claim_uuid)
    )
    assert stored == 1


async def test_physical_delete_blocked_while_children_exist(
    client: AsyncClient, session: AsyncSession, make_claim
) -> None:
    claim = await make_claim()
    await _seed_children(session, claim["id"])

    claim_uuid = uuid.UUID(claim["id"])
    db_claim = await session.get(Claim, claim_uuid)
    assert db_claim is not None

    # ON DELETE RESTRICT prevents accidental removal of the claim (and its
    # audit trail) while dependent records exist.
    with pytest.raises(IntegrityError):
        await session.delete(db_claim)
        await session.commit()
    await session.rollback()

    remaining = await session.scalar(
        select(func.count())
        .select_from(ClaimEvent)
        .where(ClaimEvent.claim_id == claim_uuid)
    )
    assert remaining == 1


async def test_physical_delete_allowed_without_children(
    client: AsyncClient, session: AsyncSession, make_claim
) -> None:
    claim = await make_claim()
    claim_uuid = uuid.UUID(claim["id"])

    db_claim = await session.get(Claim, claim_uuid)
    assert db_claim is not None
    await session.delete(db_claim)
    await session.commit()

    assert await session.get(Claim, claim_uuid) is None
