"""Phase 5: Add staging.review_decisions and non-destructive corrected_payload columns.

Revision ID: 0004_phase5_reviews
Revises: 0003_phase4_geometry
Create Date: 2026-12-04

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_phase5_reviews"
down_revision: Union[str, Sequence[str], None] = "0003_phase4_geometry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for table_name in (
        "extracted_text_blocks",
        "extracted_tables",
        "extracted_facts",
        "extracted_geometry",
    ):
        op.add_column(
            table_name,
            sa.Column("corrected_payload", sa.JSON(), nullable=True),
            schema="staging",
        )

    op.create_table(
        "review_decisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("reviewer_id", sa.String(length=128), nullable=False),
        sa.Column("original_value", sa.JSON(), nullable=True),
        sa.Column("corrected_value", sa.JSON(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["core.documents.id"],
            name=op.f("fk_review_decisions_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_decisions")),
        schema="staging",
    )
    op.create_index(op.f("ix_staging_review_decisions_document_id"), "review_decisions", ["document_id"], schema="staging")
    op.create_index(op.f("ix_staging_review_decisions_target_type"), "review_decisions", ["target_type"], schema="staging")
    op.create_index(op.f("ix_staging_review_decisions_target_id"), "review_decisions", ["target_id"], schema="staging")
    op.create_index(op.f("ix_staging_review_decisions_decision"), "review_decisions", ["decision"], schema="staging")


def downgrade() -> None:
    op.drop_table("review_decisions", schema="staging")
    for table_name in (
        "extracted_geometry",
        "extracted_facts",
        "extracted_tables",
        "extracted_text_blocks",
    ):
        op.drop_column(table_name, "corrected_payload", schema="staging")
