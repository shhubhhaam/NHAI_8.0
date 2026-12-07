"""Track extraction jobs started as a submission batch.

Revision ID: 0009_extraction_batches
Revises: 0008_project_management_catalog
Create Date: 2026-12-06

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0009_extraction_batches"
down_revision: Union[str, Sequence[str], None] = "0008_project_management_catalog"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "extraction_jobs",
        sa.Column("batch_id", sa.Uuid(), nullable=True),
        schema="staging",
    )
    op.create_index(
        op.f("ix_extraction_jobs_batch_id"),
        "extraction_jobs",
        ["batch_id"],
        unique=False,
        schema="staging",
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_extraction_jobs_batch_id"),
        table_name="extraction_jobs",
        schema="staging",
    )
    op.drop_column("extraction_jobs", "batch_id", schema="staging")
