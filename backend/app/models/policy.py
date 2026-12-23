"""Policy model."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Date, Enum as SAEnum, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import PolicyStatus, enum_values

if TYPE_CHECKING:
    from app.models.claim import Claim
    from app.models.customer import Customer


class Policy(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An insurance policy belonging to a customer."""

    __tablename__ = "policies"

    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    policy_number: Mapped[str] = mapped_column(
        String(50), nullable=False, unique=True, index=True
    )
    policy_type: Mapped[str] = mapped_column(String(100), nullable=False)
    coverage_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    premium_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[PolicyStatus] = mapped_column(
        SAEnum(
            PolicyStatus,
            name="policy_status",
            native_enum=False,
            length=20,
            values_callable=enum_values,
        ),
        nullable=False,
        default=PolicyStatus.ACTIVE,
    )

    customer: Mapped[Customer] = relationship(back_populates="policies")
    claims: Mapped[list[Claim]] = relationship(back_populates="policy")

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<Policy id={self.id} number={self.policy_number!r}>"
