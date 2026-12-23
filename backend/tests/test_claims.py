"""API tests for the claim endpoints (CRUD, references, pagination)."""

from uuid import uuid4

from httpx import AsyncClient


async def _claim_payload(customer_id: str, policy_id: str, **overrides) -> dict:
    payload = {
        "customer_id": customer_id,
        "policy_id": policy_id,
        "claim_number": "CLM-API-1",
        "claim_type": "auto_collision",
        "incident_date": "2025-05-01",
        "incident_description": "Test incident.",
        "claimed_amount": "1000.00",
        "status": "submitted",
    }
    payload.update(overrides)
    return payload


async def test_create_claim(client: AsyncClient, make_policy) -> None:
    policy = await make_policy()

    response = await client.post(
        "/api/v1/claims", json=await _claim_payload(policy["customer_id"], policy["id"])
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "submitted"
    assert body["approved_amount"] is None
    assert body["customer_id"] == policy["customer_id"]


async def test_create_claim_with_missing_customer_is_404(
    client: AsyncClient, make_policy
) -> None:
    policy = await make_policy()
    payload = await _claim_payload(str(uuid4()), policy["id"], claim_number="CLM-API-404C")

    assert (await client.post("/api/v1/claims", json=payload)).status_code == 404


async def test_create_claim_with_missing_policy_is_404(
    client: AsyncClient, make_customer
) -> None:
    customer = await make_customer()
    payload = await _claim_payload(customer["id"], str(uuid4()), claim_number="CLM-API-404P")

    assert (await client.post("/api/v1/claims", json=payload)).status_code == 404


async def test_create_claim_with_mismatched_policy_is_400(
    client: AsyncClient, make_customer, make_policy
) -> None:
    # Policy belongs to a different customer than the one in the payload.
    other_customer = await make_customer()
    policy = await make_policy()

    payload = await _claim_payload(
        other_customer["id"], policy["id"], claim_number="CLM-API-MISMATCH"
    )
    response = await client.post("/api/v1/claims", json=payload)
    assert response.status_code == 400


async def test_duplicate_claim_number_conflicts(client: AsyncClient, make_policy) -> None:
    policy = await make_policy()
    payload = await _claim_payload(
        policy["customer_id"], policy["id"], claim_number="CLM-API-DUP"
    )
    assert (await client.post("/api/v1/claims", json=payload)).status_code == 201
    assert (await client.post("/api/v1/claims", json=payload)).status_code == 409


async def test_list_claims_pagination(client: AsyncClient, make_claim) -> None:
    for _ in range(3):
        await make_claim()

    response = await client.get("/api/v1/claims", params={"limit": 2, "offset": 0})
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert len(body["items"]) == 2


async def test_get_claim_and_missing_claim(client: AsyncClient, make_claim) -> None:
    claim = await make_claim()

    assert (await client.get(f"/api/v1/claims/{claim['id']}")).status_code == 200
    assert (await client.get(f"/api/v1/claims/{uuid4()}")).status_code == 404


async def test_update_claim_status(client: AsyncClient, make_claim) -> None:
    claim = await make_claim()

    response = await client.put(
        f"/api/v1/claims/{claim['id']}",
        json={"status": "under_review", "approved_amount": "500.00"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "under_review"
    assert body["approved_amount"] == "500.00"


async def test_delete_claim(client: AsyncClient, make_claim) -> None:
    claim = await make_claim()

    assert (await client.delete(f"/api/v1/claims/{claim['id']}")).status_code == 204
    assert (await client.get(f"/api/v1/claims/{claim['id']}")).status_code == 404
