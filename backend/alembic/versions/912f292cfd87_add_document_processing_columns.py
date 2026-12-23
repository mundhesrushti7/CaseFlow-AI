"""add document processing columns

Revision ID: 912f292cfd87
Revises: ce43b650d490
Create Date: 2026-12-24 01:06:52.830446

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '912f292cfd87'
down_revision: Union[str, None] = 'ce43b650d490'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('documents', sa.Column('extracted_text', sa.Text(), nullable=True))
    op.add_column('documents', sa.Column('extracted_pages', sa.JSON(), nullable=True))
    op.add_column('documents', sa.Column('extracted_fields', sa.JSON(), nullable=True))
    op.add_column('documents', sa.Column('classification_confidence', sa.Float(), nullable=True))
    op.add_column('documents', sa.Column('classification_details', sa.JSON(), nullable=True))
    # NOT NULL with a server default so existing rows are backfilled, then the
    # default is dropped (the application always supplies a value).
    op.add_column(
        'documents',
        sa.Column('ocr_used', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.alter_column('documents', 'ocr_used', server_default=None)
    op.add_column('documents', sa.Column('processing_error', sa.Text(), nullable=True))
    op.add_column('documents', sa.Column('processed_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('documents', 'processed_at')
    op.drop_column('documents', 'processing_error')
    op.drop_column('documents', 'ocr_used')
    op.drop_column('documents', 'classification_details')
    op.drop_column('documents', 'classification_confidence')
    op.drop_column('documents', 'extracted_fields')
    op.drop_column('documents', 'extracted_pages')
    op.drop_column('documents', 'extracted_text')
