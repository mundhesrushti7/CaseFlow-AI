"""Claim model."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import ClaimStatus, enum_values

if TYPE_CHECKING:
    from app.models.agent_execution import AgentExecution
    from app.models.approval import Approval
    from app.models.claim_event import ClaimEvent
    from app.models.claim_history import ClaimHistory
    from app.models.claim_snapshot import ClaimSnapshot
    from app.models.cost_record import CostRecord
    from app.models.customer import Customer
    from app.models.document import Document
    from app.models.policy import Policy


class Claim(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An insurance claim filed against a policy."""

    __tablename__ = "claims"

    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    policy_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("policies.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    claim_number: Mapped[str] = mapped_column(
        String(50), nullable=False, unique=True, index=True
    )
    claim_type: Mapped[str] = mapped_column(String(100), nullable=False)
    incident_date: Mapped[date] = mapped_column(Date, nullable=False)
    incident_description: Mapped[str | None] = mapped_column(Text)
    claimed_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    approved_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    status: Mapped[ClaimStatus] = mapped_column(
        SAEnum(
            ClaimStatus,
            name="claim_status",
            native_enum=False,
            length=30,
            values_callable=enum_values,
        ),
        nullable=False,
        default=ClaimStatus.SUBMITTED,
    )

    # Soft-deletion flag. Claims are archived rather than physically removed so
    # that audit records (history, events, approvals, ...) are never lost.
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    customer: Mapped[Customer] = relationship(back_populates="claims")
    policy: Mapped[Policy] = relationship(back_populates="claims")

    # Child records must NOT be deleted automatically with their claim. The
    # foreign keys use ON DELETE RESTRICT, so a physical claim delete is blocked
    # while any dependent record exists (protecting the audit trail).
    documents: Mapped[list[Document]] = relationship(
        back_populates="claim", passive_deletes=True
    )
    history: Mapped[list[ClaimHistory]] = relationship(
        back_populates="claim", passive_deletes=True
    )
    agent_executions: Mapped[list[AgentExecution]] = relationship(
        back_populates="claim", passive_deletes=True
    )
    events: Mapped[list[ClaimEvent]] = relationship(
        back_populates="claim", passive_deletes=True
    )
    approvals: Mapped[list[Approval]] = relationship(
        back_populates="claim", passive_deletes=True
    )
    snapshots: Mapped[list[ClaimSnapshot]] = relationship(
        back_populates="claim", passive_deletes=True
    )
    cost_records: Mapped[list[CostRecord]] = relationship(
        back_populates="claim", passive_deletes=True
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<Claim id={self.id} number={self.claim_number!r}>"
