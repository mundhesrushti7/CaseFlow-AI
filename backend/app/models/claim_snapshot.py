"""ClaimSnapshot model - a point-in-time copy of a claim's state."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.claim import Claim


class ClaimSnapshot(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """An immutable snapshot of a claim's data."""

    __tablename__ = "claim_snapshots"

    claim_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("claims.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    snapshot_data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)

    claim: Mapped[Claim] = relationship(back_populates="snapshots")

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<ClaimSnapshot id={self.id} claim_id={self.claim_id}>"
