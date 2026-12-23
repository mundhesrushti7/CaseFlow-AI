"""soft delete documents

Revision ID: 0724e85b5d8b
Revises: 912f292cfd87
Create Date: 2026-12-24 02:02:25.395742

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0724e85b5d8b'
down_revision: Union[str, None] = '912f292cfd87'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # NOT NULL with a server default so existing rows are backfilled, then the
    # default is dropped (the application always supplies a value).
    op.add_column(
        'documents',
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.alter_column('documents', 'is_deleted', server_default=None)
    op.add_column('documents', sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f('ix_documents_is_deleted'), 'documents', ['is_deleted'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_documents_is_deleted'), table_name='documents')
    op.drop_column('documents', 'deleted_at')
    op.drop_column('documents', 'is_deleted')
