"""CostRecord model - token usage and estimated cost per agent run."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.claim import Claim


class CostRecord(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Token usage and estimated cost of a single agent execution."""

    __tablename__ = "cost_records"

    claim_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("claims.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    agent_name: Mapped[str] = mapped_column(String(150), nullable=False)
    model_name: Mapped[str] = mapped_column(String(150), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Monetary amount - Numeric (not float) to avoid rounding errors.
    estimated_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=Decimal("0")
    )

    claim: Mapped[Claim] = relationship(back_populates="cost_records")

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<CostRecord id={self.id} agent={self.agent_name!r}>"
