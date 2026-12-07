"""Phase 4: Add staging.extracted_geometry table.

Revision ID: 0003_phase4_geometry
Revises: 0002_phase3_staging
Create Date: 2026-12-03

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_phase4_geometry"
down_revision: Union[str, Sequence[str], None] = "0002_phase3_staging"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "extracted_geometry",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("extraction_job_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=False),
        sa.Column("feature_name", sa.String(length=255), nullable=True),
        sa.Column("geometry_type", sa.String(length=64), nullable=False),
        sa.Column("wkt", sa.Text(), nullable=True),
        sa.Column("srid", sa.Integer(), nullable=False),
        sa.Column("properties", sa.JSON(), nullable=True),
        sa.Column("extraction_method", sa.String(length=64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["core.documents.id"], name=op.f("fk_extracted_geometry_document_id_documents"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["evidence_id"], ["staging.source_evidence.id"], name=op.f("fk_extracted_geometry_evidence_id_source_evidence"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["extraction_job_id"], ["staging.extraction_jobs.id"], name=op.f("fk_extracted_geometry_extraction_job_id_extraction_jobs"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extracted_geometry")),
        schema="staging",
    )
    op.create_index(op.f("ix_staging_extracted_geometry_document_id"), "extracted_geometry", ["document_id"], schema="staging")
    op.create_index(op.f("ix_staging_extracted_geometry_extraction_job_id"), "extracted_geometry", ["extraction_job_id"], schema="staging")
    op.create_index(op.f("ix_staging_extracted_geometry_review_status"), "extracted_geometry", ["review_status"], schema="staging")


def downgrade() -> None:
    op.drop_table("extracted_geometry", schema="staging")
