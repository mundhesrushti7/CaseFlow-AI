"""Aggregates all API routes into a single router."""

from fastapi import APIRouter

from app.api.routes import claim_related, claims, customers, documents, health, policies

api_router = APIRouter()

# Unversioned service endpoints (Level 1).
api_router.include_router(health.router, tags=["health"])

# Versioned business endpoints (Level 2+).
v1_router = APIRouter(prefix="/api/v1")
v1_router.include_router(customers.router)
v1_router.include_router(policies.router)
v1_router.include_router(claims.router)
v1_router.include_router(claim_related.router)
v1_router.include_router(documents.router)

api_router.include_router(v1_router)
