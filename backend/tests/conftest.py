"""Shared pytest fixtures.

Level 2 tests run against a throwaway file-based SQLite database (via
``aiosqlite``) so the development PostgreSQL database is never touched.
"""

from collections.abc import AsyncGenerator, Callable

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.db.base import Base
from app.db.session import get_session
from app.main import app


@pytest_asyncio.fixture
async def engine(tmp_path) -> AsyncGenerator[AsyncEngine, None]:
    """Create a fresh SQLite database with all tables for a single test."""
    db_file = tmp_path / "test_caseflow.db"
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )

    # SQLite does not enforce foreign keys unless asked to.
    @event.listens_for(engine.sync_engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def session(engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    """A direct database session for model/service-level tests."""
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with maker() as db_session:
        yield db_session


@pytest_asyncio.fixture
async def client(engine: AsyncEngine) -> AsyncGenerator[AsyncClient, None]:
    """An HTTP client whose routes use the SQLite test database."""
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def _override_get_session() -> AsyncGenerator[AsyncSession, None]:
        async with maker() as db_session:
            yield db_session

    app.dependency_overrides[get_session] = _override_get_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def make_customer(client: AsyncClient) -> Callable:
    """Factory that creates a customer via the API and returns its JSON."""

    counter = {"n": 0}

    async def _make(**overrides) -> dict:
        counter["n"] += 1
        payload = {
            "full_name": f"Test Customer {counter['n']}",
            "email": f"customer{counter['n']}@example.com",
            "phone": "+1-555-0000",
            "address": "1 Test Street",
        }
        payload.update(overrides)
        response = await client.post("/api/v1/customers", json=payload)
        assert response.status_code == 201, response.text
        return response.json()

    return _make


@pytest_asyncio.fixture
async def make_policy(client: AsyncClient, make_customer: Callable) -> Callable:
    """Factory that creates a policy for a (new or given) customer."""

    counter = {"n": 0}

    async def _make(customer_id: str | None = None, **overrides) -> dict:
        counter["n"] += 1
        if customer_id is None:
            customer_id = (await make_customer())["id"]
        payload = {
            "customer_id": customer_id,
            "policy_number": f"POL-TEST-{counter['n']}",
            "policy_type": "auto",
            "coverage_amount": "10000.00",
            "premium_amount": "500.00",
            "start_date": "2025-01-01",
            "end_date": "2026-01-01",
            "status": "active",
        }
        payload.update(overrides)
        response = await client.post("/api/v1/policies", json=payload)
        assert response.status_code == 201, response.text
        return response.json()

    return _make


@pytest_asyncio.fixture
async def make_claim(client: AsyncClient, make_policy: Callable) -> Callable:
    """Factory that creates a claim for a (new or given) policy."""

    counter = {"n": 0}

    async def _make(policy: dict | None = None, **overrides) -> dict:
        counter["n"] += 1
        if policy is None:
            policy = await make_policy()
        payload = {
            "customer_id": policy["customer_id"],
            "policy_id": policy["id"],
            "claim_number": f"CLM-TEST-{counter['n']}",
            "claim_type": "auto_collision",
            "incident_date": "2025-05-01",
            "incident_description": "Test incident.",
            "claimed_amount": "1000.00",
            "status": "submitted",
        }
        payload.update(overrides)
        response = await client.post("/api/v1/claims", json=payload)
        assert response.status_code == 201, response.text
        return response.json()

    return _make
