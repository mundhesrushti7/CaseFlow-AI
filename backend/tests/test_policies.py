"""API tests for the policy endpoints (CRUD, references, validation)."""

from uuid import uuid4

from httpx import AsyncClient


async def test_create_policy_for_customer(client: AsyncClient, make_customer) -> None:
    customer = await make_customer()

    response = await client.post(
        "/api/v1/policies",
        json={
            "customer_id": customer["id"],
            "policy_number": "POL-API-1",
            "policy_type": "home",
            "coverage_amount": "150000.00",
            "premium_amount": "2400.00",
            "start_date": "2025-01-01",
            "end_date": "2026-01-01",
            "status": "active",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["customer_id"] == customer["id"]
    assert body["status"] == "active"


async def test_create_policy_for_missing_customer_is_404(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/policies",
        json={
            "customer_id": str(uuid4()),
            "policy_number": "POL-API-2",
            "policy_type": "home",
            "coverage_amount": "1000.00",
            "premium_amount": "100.00",
            "start_date": "2025-01-01",
            "end_date": "2026-01-01",
            "status": "active",
        },
    )
    assert response.status_code == 404


async def test_policy_date_order_validation(client: AsyncClient, make_customer) -> None:
    customer = await make_customer()

    response = await client.post(
        "/api/v1/policies",
        json={
            "customer_id": customer["id"],
            "policy_number": "POL-API-3",
            "policy_type": "home",
            "coverage_amount": "1000.00",
            "premium_amount": "100.00",
            "start_date": "2026-01-01",
            "end_date": "2025-01-01",  # before start_date
            "status": "active",
        },
    )
    assert response.status_code == 422


async def test_duplicate_policy_number_conflicts(client: AsyncClient, make_customer) -> None:
    customer = await make_customer()
    payload = {
        "customer_id": customer["id"],
        "policy_number": "POL-API-DUP",
        "policy_type": "home",
        "coverage_amount": "1000.00",
        "premium_amount": "100.00",
        "start_date": "2025-01-01",
        "end_date": "2026-01-01",
        "status": "active",
    }
    assert (await client.post("/api/v1/policies", json=payload)).status_code == 201
    assert (await client.post("/api/v1/policies", json=payload)).status_code == 409


async def test_list_policies_pagination(client: AsyncClient, make_policy) -> None:
    for _ in range(3):
        await make_policy()

    response = await client.get("/api/v1/policies", params={"limit": 2, "offset": 0})
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert len(body["items"]) == 2


async def test_get_and_update_policy(client: AsyncClient, make_policy) -> None:
    policy = await make_policy()

    fetched = await client.get(f"/api/v1/policies/{policy['id']}")
    assert fetched.status_code == 200

    updated = await client.put(
        f"/api/v1/policies/{policy['id']}",
        json={"status": "cancelled"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "cancelled"


async def test_delete_policy(client: AsyncClient, make_policy) -> None:
    policy = await make_policy()

    deleted = await client.delete(f"/api/v1/policies/{policy['id']}")
    assert deleted.status_code == 204

    assert (await client.get(f"/api/v1/policies/{policy['id']}")).status_code == 404


async def test_delete_policy_with_claim_conflicts(
    client: AsyncClient, make_policy, make_claim
) -> None:
    policy = await make_policy()
    await make_claim(policy=policy)

    response = await client.delete(f"/api/v1/policies/{policy['id']}")
    assert response.status_code == 409
