"""add extracted medicines to documents

Revision ID: b7f1c9a4e2d3
Revises: 0724e85b5d8b
Create Date: 2026-12-24 02:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b7f1c9a4e2d3'
down_revision: Union[str, None] = '0724e85b5d8b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Nested prescription medicine rows; NULL for every non-prescription
    # document, so no backfill is required.
    op.add_column('documents', sa.Column('extracted_medicines', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('documents', 'extracted_medicines')
