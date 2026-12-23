"""API tests for the customer endpoints (CRUD, pagination, validation)."""

from uuid import uuid4

from httpx import AsyncClient


async def test_create_and_get_customer(client: AsyncClient) -> None:
    create = await client.post(
        "/api/v1/customers",
        json={
            "full_name": "Jane Doe",
            "email": "jane.doe@example.com",
            "phone": "+1-555-0100",
            "address": "10 Example Way",
        },
    )
    assert create.status_code == 201
    body = create.json()
    assert body["full_name"] == "Jane Doe"
    assert body["email"] == "jane.doe@example.com"
    assert "id" in body and "created_at" in body and "updated_at" in body

    fetched = await client.get(f"/api/v1/customers/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == body["id"]


async def test_get_missing_customer_returns_404(client: AsyncClient) -> None:
    response = await client.get(f"/api/v1/customers/{uuid4()}")
    assert response.status_code == 404
    assert "detail" in response.json()


async def test_invalid_email_is_rejected(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/customers",
        json={"full_name": "Bad Email", "email": "not-an-email"},
    )
    assert response.status_code == 422


async def test_list_customers_pagination(client: AsyncClient, make_customer) -> None:
    for _ in range(3):
        await make_customer()

    first_page = await client.get("/api/v1/customers", params={"limit": 2, "offset": 0})
    assert first_page.status_code == 200
    body = first_page.json()
    assert body["total"] == 3
    assert body["limit"] == 2
    assert body["offset"] == 0
    assert len(body["items"]) == 2

    second_page = await client.get("/api/v1/customers", params={"limit": 2, "offset": 2})
    assert len(second_page.json()["items"]) == 1


async def test_invalid_pagination_is_rejected(client: AsyncClient) -> None:
    response = await client.get("/api/v1/customers", params={"limit": 0})
    assert response.status_code == 422


async def test_update_customer_partial(client: AsyncClient, make_customer) -> None:
    customer = await make_customer()

    response = await client.put(
        f"/api/v1/customers/{customer['id']}",
        json={"full_name": "Renamed Person"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["full_name"] == "Renamed Person"
    # Untouched fields are preserved.
    assert body["email"] == customer["email"]


async def test_delete_customer(client: AsyncClient, make_customer) -> None:
    customer = await make_customer()

    delete = await client.delete(f"/api/v1/customers/{customer['id']}")
    assert delete.status_code == 204

    assert (await client.get(f"/api/v1/customers/{customer['id']}")).status_code == 404


async def test_delete_customer_with_policy_conflicts(
    client: AsyncClient, make_customer, make_policy
) -> None:
    customer = await make_customer()
    await make_policy(customer_id=customer["id"])

    response = await client.delete(f"/api/v1/customers/{customer['id']}")
    assert response.status_code == 409
    assert "detail" in response.json()
