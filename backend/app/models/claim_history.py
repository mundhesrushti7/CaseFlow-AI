"""ClaimHistory model - an audit trail of claim status changes."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.claim import Claim


class ClaimHistory(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A record of a claim moving from one status to another."""

    __tablename__ = "claim_history"

    claim_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("claims.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    previous_status: Mapped[str | None] = mapped_column(String(30))
    new_status: Mapped[str] = mapped_column(String(30), nullable=False)
    remarks: Mapped[str | None] = mapped_column(Text)
    changed_by: Mapped[str | None] = mapped_column(String(150))

    claim: Mapped[Claim] = relationship(back_populates="history")

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<ClaimHistory id={self.id} {self.previous_status}->{self.new_status}>"
