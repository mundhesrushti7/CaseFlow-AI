"""soft delete claims and restrict child fks

Revision ID: ce43b650d490
Revises: 352ab2ec2e9d
Create Date: 2026-12-24 00:22:38.368897

Replaces ON DELETE CASCADE with ON DELETE RESTRICT on every claim child table so
that audit records can never be removed by deleting a claim, and adds soft
deletion columns (``is_deleted`` / ``deleted_at``) to ``claims``.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'ce43b650d490'
down_revision: Union[str, None] = '352ab2ec2e9d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Child tables whose claim_id FK must change from CASCADE to RESTRICT.
_CHILD_TABLES = (
    "agent_executions",
    "approvals",
    "claim_events",
    "claim_history",
    "claim_snapshots",
    "cost_records",
    "documents",
)


def _fk_name(table: str) -> str:
    """Return the FK constraint name used by the initial migration."""
    return f"{table}_claim_id_fkey"


def upgrade() -> None:
    # 1. Soft-deletion columns. ``is_deleted`` is backfilled for existing rows
    #    via a server default which is then dropped so the schema matches the
    #    model (the value is set in Python).
    op.add_column(
        "claims",
        sa.Column(
            "is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.alter_column("claims", "is_deleted", server_default=None)
    op.add_column(
        "claims", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index(
        op.f("ix_claims_is_deleted"), "claims", ["is_deleted"], unique=False
    )

    # 2. Protect dependent/audit records: swap CASCADE for RESTRICT so a claim
    #    cannot be physically deleted while any dependent row exists.
    for table in _CHILD_TABLES:
        op.drop_constraint(_fk_name(table), table, type_="foreignkey")
        op.create_foreign_key(
            _fk_name(table),
            table,
            "claims",
            ["claim_id"],
            ["id"],
            ondelete="RESTRICT",
        )


def downgrade() -> None:
    for table in _CHILD_TABLES:
        op.drop_constraint(_fk_name(table), table, type_="foreignkey")
        op.create_foreign_key(
            _fk_name(table),
            table,
            "claims",
            ["claim_id"],
            ["id"],
            ondelete="CASCADE",
        )

    op.drop_index(op.f("ix_claims_is_deleted"), table_name="claims")
    op.drop_column("claims", "deleted_at")
    op.drop_column("claims", "is_deleted")
