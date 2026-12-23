"""SQLAlchemy ORM models.

Importing this package registers every model on ``Base.metadata`` so that
Alembic autogenerate and mapper configuration see the full schema.
"""

from app.models.agent_execution import AgentExecution
from app.models.approval import Approval
from app.models.claim import Claim
from app.models.claim_event import ClaimEvent
from app.models.claim_history import ClaimHistory
from app.models.claim_snapshot import ClaimSnapshot
from app.models.cost_record import CostRecord
from app.models.customer import Customer
from app.models.document import Document
from app.models.enums import (
    AgentExecutionStatus,
    ApprovalDecision,
    ClaimStatus,
    DocumentProcessingStatus,
    DocumentType,
    PolicyStatus,
)
from app.models.policy import Policy

__all__ = [
    "AgentExecution",
    "AgentExecutionStatus",
    "Approval",
    "ApprovalDecision",
    "Claim",
    "ClaimEvent",
    "ClaimHistory",
    "ClaimSnapshot",
    "ClaimStatus",
    "CostRecord",
    "Customer",
    "Document",
    "DocumentProcessingStatus",
    "DocumentType",
    "Policy",
    "PolicyStatus",
]
