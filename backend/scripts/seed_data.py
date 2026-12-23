"""Seed the database with fictional sample data.

Run from the ``backend/`` directory::

    python scripts/seed_data.py

The script is idempotent: it looks up records by their natural keys (email,
policy number, claim number) and only inserts what is missing, so running it
multiple times never duplicates data. All names and details are entirely
fictional.
"""

import asyncio
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

# Make the ``app`` package importable when run as a standalone script.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from app.db.session import AsyncSessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    Claim,
    ClaimEvent,
    ClaimHistory,
    ClaimStatus,
    Customer,
    Policy,
    PolicyStatus,
)

# --------------------------------------------------------------------------
# Fictional source data
# --------------------------------------------------------------------------

CUSTOMERS: list[dict] = [
    {
        "full_name": "Alice Johnson",
        "email": "alice.johnson@example.com",
        "phone": "+1-555-0101",
        "address": "12 Maple Street, Springfield",
    },
    {
        "full_name": "Brian Smith",
        "email": "brian.smith@example.com",
        "phone": "+1-555-0102",
        "address": "88 Oak Avenue, Riverside",
    },
    {
        "full_name": "Carla Mendoza",
        "email": "carla.mendoza@example.com",
        "phone": "+1-555-0103",
        "address": "5 Elm Road, Lakeside",
    },
    {
        "full_name": "David Chen",
        "email": "david.chen@example.com",
        "phone": "+1-555-0104",
        "address": "210 Pine Lane, Hillview",
    },
    {
        "full_name": "Emma Brown",
        "email": "emma.brown@example.com",
        "phone": "+1-555-0105",
        "address": "47 Cedar Court, Fairview",
    },
]

# Keyed by customer email.
POLICIES: list[dict] = [
    {
        "customer_email": "alice.johnson@example.com",
        "policy_number": "POL-1001",
        "policy_type": "auto",
        "coverage_amount": Decimal("25000.00"),
        "premium_amount": Decimal("1200.00"),
        "start_date": date(2025, 1, 1),
        "end_date": date(2026, 1, 1),
        "status": PolicyStatus.ACTIVE,
    },
    {
        "customer_email": "brian.smith@example.com",
        "policy_number": "POL-1002",
        "policy_type": "home",
        "coverage_amount": Decimal("150000.00"),
        "premium_amount": Decimal("2400.00"),
        "start_date": date(2025, 3, 1),
        "end_date": date(2026, 3, 1),
        "status": PolicyStatus.ACTIVE,
    },
    {
        "customer_email": "carla.mendoza@example.com",
        "policy_number": "POL-1003",
        "policy_type": "health",
        "coverage_amount": Decimal("50000.00"),
        "premium_amount": Decimal("3600.00"),
        "start_date": date(2025, 2, 15),
        "end_date": date(2026, 2, 15),
        "status": PolicyStatus.ACTIVE,
    },
    {
        "customer_email": "david.chen@example.com",
        "policy_number": "POL-1004",
        "policy_type": "travel",
        "coverage_amount": Decimal("20000.00"),
        "premium_amount": Decimal("800.00"),
        "start_date": date(2025, 6, 1),
        "end_date": date(2025, 9, 1),
        "status": PolicyStatus.PENDING,
    },
    {
        "customer_email": "emma.brown@example.com",
        "policy_number": "POL-1005",
        "policy_type": "life",
        "coverage_amount": Decimal("300000.00"),
        "premium_amount": Decimal("6000.00"),
        "start_date": date(2024, 12, 1),
        "end_date": date(2029, 12, 1),
        "status": PolicyStatus.ACTIVE,
    },
    {
        "customer_email": "alice.johnson@example.com",
        "policy_number": "POL-1006",
        "policy_type": "auto",
        "coverage_amount": Decimal("18000.00"),
        "premium_amount": Decimal("950.00"),
        "start_date": date(2023, 1, 1),
        "end_date": date(2024, 1, 1),
        "status": PolicyStatus.EXPIRED,
    },
]

# Keyed by policy number. Each claim also creates an initial status-history
# entry and a "claim_submitted" event.
CLAIMS: list[dict] = [
    {
        "claim_number": "CLM-2001",
        "policy_number": "POL-1001",
        "claim_type": "auto_collision",
        "incident_date": date(2025, 4, 10),
        "incident_description": "Rear-end collision at a traffic light.",
        "claimed_amount": Decimal("4200.00"),
        "status": ClaimStatus.SUBMITTED,
    },
    {
        "claim_number": "CLM-2002",
        "policy_number": "POL-1001",
        "claim_type": "auto_theft",
        "incident_date": date(2025, 5, 2),
        "incident_description": "Vehicle stolen from residential parking.",
        "claimed_amount": Decimal("15500.00"),
        "status": ClaimStatus.PROCESSING,
    },
    {
        "claim_number": "CLM-2003",
        "policy_number": "POL-1002",
        "claim_type": "water_damage",
        "incident_date": date(2025, 3, 22),
        "incident_description": "Burst pipe flooded the kitchen ceiling.",
        "claimed_amount": Decimal("9800.00"),
        "status": ClaimStatus.UNDER_REVIEW,
    },
    {
        "claim_number": "CLM-2004",
        "policy_number": "POL-1002",
        "claim_type": "fire_damage",
        "incident_date": date(2025, 2, 8),
        "incident_description": "Electrical fire damaged the garage.",
        "claimed_amount": Decimal("32000.00"),
        "status": ClaimStatus.AWAITING_INFORMATION,
    },
    {
        "claim_number": "CLM-2005",
        "policy_number": "POL-1003",
        "claim_type": "medical",
        "incident_date": date(2025, 6, 14),
        "incident_description": "Outpatient surgery and follow-up care.",
        "claimed_amount": Decimal("7400.00"),
        "approved_amount": Decimal("6800.00"),
        "status": ClaimStatus.APPROVED,
    },
    {
        "claim_number": "CLM-2006",
        "policy_number": "POL-1003",
        "claim_type": "hospitalization",
        "incident_date": date(2025, 1, 30),
        "incident_description": "Extended hospital stay for observation.",
        "claimed_amount": Decimal("21000.00"),
        "status": ClaimStatus.REJECTED,
    },
    {
        "claim_number": "CLM-2007",
        "policy_number": "POL-1004",
        "claim_type": "trip_cancellation",
        "incident_date": date(2025, 7, 12),
        "incident_description": "Trip cancelled due to severe weather.",
        "claimed_amount": Decimal("1600.00"),
        "approved_amount": Decimal("1600.00"),
        "status": ClaimStatus.CLOSED,
    },
    {
        "claim_number": "CLM-2008",
        "policy_number": "POL-1005",
        "claim_type": "life_claim",
        "incident_date": date(2025, 8, 1),
        "incident_description": "Policy benefit claim filed by beneficiary.",
        "claimed_amount": Decimal("120000.00"),
        "status": ClaimStatus.SUBMITTED,
    },
    {
        "claim_number": "CLM-2009",
        "policy_number": "POL-1006",
        "claim_type": "auto_collision",
        "incident_date": date(2023, 11, 5),
        "incident_description": "Minor collision in a shopping centre car park.",
        "claimed_amount": Decimal("2300.00"),
        "approved_amount": Decimal("2100.00"),
        "status": ClaimStatus.APPROVED,
    },
    {
        "claim_number": "CLM-2010",
        "policy_number": "POL-1005",
        "claim_type": "life_claim",
        "incident_date": date(2025, 9, 9),
        "incident_description": "Critical illness rider claim under review.",
        "claimed_amount": Decimal("45000.00"),
        "status": ClaimStatus.UNDER_REVIEW,
    },
    {
        "claim_number": "CLM-2011",
        "policy_number": "POL-1003",
        "claim_type": "medical",
        "incident_date": date(2025, 10, 3),
        "incident_description": "Specialist consultation and diagnostics.",
        "claimed_amount": Decimal("3200.00"),
        "status": ClaimStatus.PROCESSING,
    },
    {
        "claim_number": "CLM-2012",
        "policy_number": "POL-1002",
        "claim_type": "water_damage",
        "incident_date": date(2025, 11, 18),
        "incident_description": "Storm water ingress damaged the basement.",
        "claimed_amount": Decimal("5400.00"),
        "approved_amount": Decimal("5000.00"),
        "status": ClaimStatus.CLOSED,
    },
]

# Status transitions recorded as history for specific claims.
# Maps claim_number -> list of (previous_status, new_status, changed_by, remarks).
HISTORY: dict[str, list[tuple[str | None, str, str, str]]] = {
    "CLM-2002": [
        (None, "submitted", "system", "Claim submitted by customer."),
        ("submitted", "processing", "adjuster01", "Documents received; processing."),
    ],
    "CLM-2003": [
        (None, "submitted", "system", "Claim submitted by customer."),
        ("submitted", "under_review", "adjuster02", "Assigned for manual review."),
    ],
    "CLM-2004": [
        (None, "submitted", "system", "Claim submitted by customer."),
        (
            "submitted",
            "awaiting_information",
            "adjuster02",
            "Awaiting fire department report.",
        ),
    ],
    "CLM-2005": [
        (None, "submitted", "system", "Claim submitted by customer."),
        ("submitted", "under_review", "adjuster03", "Under medical review."),
        ("under_review", "approved", "adjuster03", "Claim approved for partial payout."),
    ],
    "CLM-2006": [
        (None, "submitted", "system", "Claim submitted by customer."),
        ("submitted", "under_review", "adjuster03", "Under review."),
        ("under_review", "rejected", "adjuster03", "Not covered under policy terms."),
    ],
    "CLM-2007": [
        (None, "submitted", "system", "Claim submitted by customer."),
        ("submitted", "approved", "adjuster04", "Approved in full."),
        ("approved", "closed", "system", "Payout completed; claim closed."),
    ],
}

# Structured events recorded for specific claims.
# Maps claim_number -> list of (event_type, description, event_data).
EVENTS: dict[str, list[tuple[str, str, dict]]] = {
    "CLM-2001": [
        ("claim_submitted", "Claim created by customer portal.", {"channel": "web"}),
    ],
    "CLM-2002": [
        ("claim_submitted", "Claim created by customer portal.", {"channel": "web"}),
        ("status_changed", "Moved to processing.", {"to": "processing"}),
    ],
    "CLM-2003": [
        ("claim_submitted", "Claim created by customer portal.", {"channel": "web"}),
        ("document_requested", "Requested plumber's report.", {"type": "report"}),
    ],
    "CLM-2005": [
        ("claim_submitted", "Claim created by customer portal.", {"channel": "web"}),
        ("status_changed", "Moved to under_review.", {"to": "under_review"}),
        ("status_changed", "Moved to approved.", {"to": "approved"}),
    ],
    "CLM-2007": [
        ("claim_submitted", "Claim created by customer portal.", {"channel": "web"}),
        ("status_changed", "Moved to approved.", {"to": "approved"}),
        ("claim_closed", "Claim closed after payout.", {"payout": "1600.00"}),
    ],
}


async def _get_customer(session: AsyncSession, email: str) -> Customer | None:
    return await session.scalar(select(Customer).where(Customer.email == email))


async def _get_policy(session: AsyncSession, number: str) -> Policy | None:
    return await session.scalar(select(Policy).where(Policy.policy_number == number))


async def _get_claim(session: AsyncSession, number: str) -> Claim | None:
    return await session.scalar(select(Claim).where(Claim.claim_number == number))


async def seed() -> None:
    """Insert any missing sample records (idempotent)."""
    async with AsyncSessionLocal() as session:
        # --- Customers -------------------------------------------------
        customers: dict[str, Customer] = {}
        for row in CUSTOMERS:
            customer = await _get_customer(session, row["email"])
            if customer is None:
                customer = Customer(**row)
                session.add(customer)
                await session.flush()
            customers[row["email"]] = customer

        # --- Policies --------------------------------------------------
        policies: dict[str, Policy] = {}
        for row in POLICIES:
            existing = await _get_policy(session, row["policy_number"])
            if existing is None:
                customer = customers[row["customer_email"]]
                existing = Policy(
                    customer_id=customer.id,
                    policy_number=row["policy_number"],
                    policy_type=row["policy_type"],
                    coverage_amount=row["coverage_amount"],
                    premium_amount=row["premium_amount"],
                    start_date=row["start_date"],
                    end_date=row["end_date"],
                    status=row["status"],
                )
                session.add(existing)
                await session.flush()
            policies[row["policy_number"]] = existing

        # --- Claims ----------------------------------------------------
        claims: dict[str, Claim] = {}
        for row in CLAIMS:
            existing = await _get_claim(session, row["claim_number"])
            if existing is None:
                policy = policies[row["policy_number"]]
                existing = Claim(
                    customer_id=policy.customer_id,
                    policy_id=policy.id,
                    claim_number=row["claim_number"],
                    claim_type=row["claim_type"],
                    incident_date=row["incident_date"],
                    incident_description=row["incident_description"],
                    claimed_amount=row["claimed_amount"],
                    approved_amount=row.get("approved_amount"),
                    status=row["status"],
                )
                session.add(existing)
                await session.flush()
            claims[row["claim_number"]] = existing

        # --- Claim history --------------------------------------------
        for claim_number, transitions in HISTORY.items():
            claim = claims[claim_number]
            existing_count = await session.scalar(
                select(ClaimHistory.id).where(ClaimHistory.claim_id == claim.id).limit(1)
            )
            if existing_count is not None:
                continue
            for previous_status, new_status, changed_by, remarks in transitions:
                session.add(
                    ClaimHistory(
                        claim_id=claim.id,
                        previous_status=previous_status,
                        new_status=new_status,
                        remarks=remarks,
                        changed_by=changed_by,
                    )
                )

        # --- Claim events ---------------------------------------------
        for claim_number, events in EVENTS.items():
            claim = claims[claim_number]
            existing_count = await session.scalar(
                select(ClaimEvent.id).where(ClaimEvent.claim_id == claim.id).limit(1)
            )
            if existing_count is not None:
                continue
            for event_type, description, event_data in events:
                session.add(
                    ClaimEvent(
                        claim_id=claim.id,
                        event_type=event_type,
                        description=description,
                        event_data=event_data,
                    )
                )

        await session.commit()

    print("Seed complete.")


if __name__ == "__main__":
    asyncio.run(seed())
