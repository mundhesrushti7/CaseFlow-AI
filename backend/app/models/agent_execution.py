"""AgentExecution model - one run of an AI agent against a claim.

Populated in later levels when AI agents are implemented; no execution logic
lives here yet.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin
from app.models.enums import AgentExecutionStatus, enum_values

if TYPE_CHECKING:
    from app.models.claim import Claim


class AgentExecution(UUIDPrimaryKeyMixin, Base):
    """A single execution of an agent for a claim."""

    __tablename__ = "agent_executions"

    claim_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("claims.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    agent_name: Mapped[str] = mapped_column(String(150), nullable=False)
    execution_status: Mapped[AgentExecutionStatus] = mapped_column(
        SAEnum(
            AgentExecutionStatus,
            name="agent_execution_status",
            native_enum=False,
            length=20,
            values_callable=enum_values,
        ),
        nullable=False,
        default=AgentExecutionStatus.PENDING,
    )
    input_summary: Mapped[str | None] = mapped_column(Text)
    output_summary: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Wall-clock duration in seconds (a duration, not a monetary amount).
    execution_time: Mapped[float | None] = mapped_column(Float)
    error_message: Mapped[str | None] = mapped_column(Text)

    claim: Mapped[Claim] = relationship(back_populates="agent_executions")

    def __repr__(self) -> str:  # pragma: no cover - debugging helper
        return f"<AgentExecution id={self.id} agent={self.agent_name!r}>"
