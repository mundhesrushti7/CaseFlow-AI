"""ClaimEvent model - a structured timeline entry for a claim."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.claim import Claim


class ClaimEvent(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """An event that happened during a claim's lifecycle."""

    __tablename__ = "claim_events"

    claim_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("claims.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    event_data: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    claim: Mapped[Claim] = relationship(back_populates="events")

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<ClaimEvent id={self.id} type={self.event_type!r}>"
