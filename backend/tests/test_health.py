"""Tests for the application health-check endpoint."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_ok() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "CaseFlow AI"
    assert body["version"] == "0.1.0"
    # Database may or may not be running locally; the endpoint must still answer.
    assert body["database"] in {"connected", "unavailable"}


def test_openapi_exposes_health_route() -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/health" in response.json()["paths"]
