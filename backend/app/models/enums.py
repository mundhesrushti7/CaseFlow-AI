"""Enumerations shared by the models and schemas.

Statuses are stored in the database as strings (``native_enum=False``) with a
CHECK constraint, which keeps the schema portable across PostgreSQL and SQLite.
"""

from enum import Enum as PyEnum


def enum_values(enum_cls: type[PyEnum]) -> list[str]:
    """Return the values of an enum, used to persist/read plain strings."""
    return [member.value for member in enum_cls]


class ClaimStatus(str, PyEnum):
    """Lifecycle status of a claim."""

    SUBMITTED = "submitted"
    PROCESSING = "processing"
    UNDER_REVIEW = "under_review"
    AWAITING_INFORMATION = "awaiting_information"
    APPROVED = "approved"
    REJECTED = "rejected"
    CLOSED = "closed"


class PolicyStatus(str, PyEnum):
    """Lifecycle status of a policy."""

    ACTIVE = "active"
    PENDING = "pending"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class DocumentProcessingStatus(str, PyEnum):
    """Processing state of an uploaded document."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class AgentExecutionStatus(str, PyEnum):
    """Execution state of an AI agent run."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"


class ApprovalDecision(str, PyEnum):
    """Outcome of a human review decision."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
