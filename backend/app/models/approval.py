"""Approval model - a reviewer decision on a claim.

The model exists now; the human approval workflow is implemented in Level 8.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Enum as SAEnum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin
from app.models.enums import ApprovalDecision, enum_values

if TYPE_CHECKING:
    from app.models.claim import Claim


class Approval(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A recorded approval decision for a claim."""

    __tablename__ = "approvals"

    claim_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("claims.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    reviewer_name: Mapped[str] = mapped_column(String(150), nullable=False)
    decision: Mapped[ApprovalDecision] = mapped_column(
        SAEnum(
            ApprovalDecision,
            name="approval_decision",
            native_enum=False,
            length=20,
            values_callable=enum_values,
        ),
        nullable=False,
        default=ApprovalDecision.PENDING,
    )
    comments: Mapped[str | None] = mapped_column(Text)

    claim: Mapped[Claim] = relationship(back_populates="approvals")

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<Approval id={self.id} decision={self.decision}>"
