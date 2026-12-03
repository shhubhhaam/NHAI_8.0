"""Phase 3: Create staging tables and source_evidence provenance.

Revision ID: 0002_phase3_staging
Revises: 0001_phase1_core
Create Date: 2026-12-03

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0002_phase3_staging"
down_revision: Union[str, Sequence[str], None] = "0001_phase1_core"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "extraction_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("extractor_version", sa.String(length=32), nullable=False),
        sa.Column("raw_artifact_path", sa.String(length=512), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["core.documents.id"],
            name=op.f("fk_extraction_jobs_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["submission_id"],
            ["core.submissions.id"],
            name=op.f("fk_extraction_jobs_submission_id_submissions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extraction_jobs")),
        schema="staging",
    )
    op.create_index(op.f("ix_staging_extraction_jobs_document_id"), "extraction_jobs", ["document_id"], schema="staging")
    op.create_index(op.f("ix_staging_extraction_jobs_submission_id"), "extraction_jobs", ["submission_id"], schema="staging")
    op.create_index(op.f("ix_staging_extraction_jobs_status"), "extraction_jobs", ["status"], schema="staging")

    op.create_table(
        "source_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("extraction_job_id", sa.Uuid(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("sheet_name", sa.String(length=128), nullable=True),
        sa.Column("table_number", sa.Integer(), nullable=True),
        sa.Column("row_index", sa.Integer(), nullable=True),
        sa.Column("column_index", sa.Integer(), nullable=True),
        sa.Column("cell_ref", sa.String(length=32), nullable=True),
        sa.Column("bounding_box", sa.JSON(), nullable=True),
        sa.Column("raw_text", sa.Text(), nullable=True),
        sa.Column("extraction_method", sa.String(length=64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["core.documents.id"],
            name=op.f("fk_source_evidence_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["extraction_job_id"],
            ["staging.extraction_jobs.id"],
            name=op.f("fk_source_evidence_extraction_job_id_extraction_jobs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_evidence")),
        schema="staging",
    )
    op.create_index(op.f("ix_staging_source_evidence_document_id"), "source_evidence", ["document_id"], schema="staging")
    op.create_index(op.f("ix_staging_source_evidence_extraction_job_id"), "source_evidence", ["extraction_job_id"], schema="staging")

    op.create_table(
        "extracted_text_blocks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("extraction_job_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("block_index", sa.Integer(), nullable=False),
        sa.Column("section_heading", sa.String(length=255), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("bounding_box", sa.JSON(), nullable=True),
        sa.Column("extraction_method", sa.String(length=64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["core.documents.id"], name=op.f("fk_extracted_text_blocks_document_id_documents"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["evidence_id"], ["staging.source_evidence.id"], name=op.f("fk_extracted_text_blocks_evidence_id_source_evidence"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["extraction_job_id"], ["staging.extraction_jobs.id"], name=op.f("fk_extracted_text_blocks_extraction_job_id_extraction_jobs"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extracted_text_blocks")),
        schema="staging",
    )
    op.create_index(op.f("ix_staging_extracted_text_blocks_document_id"), "extracted_text_blocks", ["document_id"], schema="staging")
    op.create_index(op.f("ix_staging_extracted_text_blocks_extraction_job_id"), "extracted_text_blocks", ["extraction_job_id"], schema="staging")
    op.create_index(op.f("ix_staging_extracted_text_blocks_review_status"), "extracted_text_blocks", ["review_status"], schema="staging")

    op.create_table(
        "extracted_tables",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("extraction_job_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("sheet_name", sa.String(length=128), nullable=True),
        sa.Column("table_number", sa.Integer(), nullable=False),
        sa.Column("headers", sa.JSON(), nullable=False),
        sa.Column("rows", sa.JSON(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("col_count", sa.Integer(), nullable=False),
        sa.Column("extraction_method", sa.String(length=64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["core.documents.id"], name=op.f("fk_extracted_tables_document_id_documents"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["evidence_id"], ["staging.source_evidence.id"], name=op.f("fk_extracted_tables_evidence_id_source_evidence"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["extraction_job_id"], ["staging.extraction_jobs.id"], name=op.f("fk_extracted_tables_extraction_job_id_extraction_jobs"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extracted_tables")),
        schema="staging",
    )
    op.create_index(op.f("ix_staging_extracted_tables_document_id"), "extracted_tables", ["document_id"], schema="staging")
    op.create_index(op.f("ix_staging_extracted_tables_extraction_job_id"), "extracted_tables", ["extraction_job_id"], schema="staging")
    op.create_index(op.f("ix_staging_extracted_tables_review_status"), "extracted_tables", ["review_status"], schema="staging")

    op.create_table(
        "extracted_facts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("extraction_job_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=False),
        sa.Column("fact_type", sa.String(length=64), nullable=False),
        sa.Column("parameter_name", sa.String(length=128), nullable=False),
        sa.Column("raw_value", sa.Text(), nullable=False),
        sa.Column("numeric_value", sa.Float(), nullable=True),
        sa.Column("unit", sa.String(length=32), nullable=True),
        sa.Column("context", sa.JSON(), nullable=True),
        sa.Column("extraction_method", sa.String(length=64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["core.documents.id"], name=op.f("fk_extracted_facts_document_id_documents"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["evidence_id"], ["staging.source_evidence.id"], name=op.f("fk_extracted_facts_evidence_id_source_evidence"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["extraction_job_id"], ["staging.extraction_jobs.id"], name=op.f("fk_extracted_facts_extraction_job_id_extraction_jobs"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extracted_facts")),
        schema="staging",
    )
    op.create_index(op.f("ix_staging_extracted_facts_document_id"), "extracted_facts", ["document_id"], schema="staging")
    op.create_index(op.f("ix_staging_extracted_facts_extraction_job_id"), "extracted_facts", ["extraction_job_id"], schema="staging")
    op.create_index(op.f("ix_staging_extracted_facts_review_status"), "extracted_facts", ["review_status"], schema="staging")

    op.create_table(
        "extraction_warnings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("extraction_job_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        sa.Column("check_name", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["core.documents.id"], name=op.f("fk_extraction_warnings_document_id_documents"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["evidence_id"], ["staging.source_evidence.id"], name=op.f("fk_extraction_warnings_evidence_id_source_evidence"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["extraction_job_id"], ["staging.extraction_jobs.id"], name=op.f("fk_extraction_warnings_extraction_job_id_extraction_jobs"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extraction_warnings")),
        schema="staging",
    )
    op.create_index(op.f("ix_staging_extraction_warnings_check_name"), "extraction_warnings", ["check_name"], schema="staging")
    op.create_index(op.f("ix_staging_extraction_warnings_document_id"), "extraction_warnings", ["document_id"], schema="staging")
    op.create_index(op.f("ix_staging_extraction_warnings_extraction_job_id"), "extraction_warnings", ["extraction_job_id"], schema="staging")
    op.create_index(op.f("ix_staging_extraction_warnings_severity"), "extraction_warnings", ["severity"], schema="staging")


def downgrade() -> None:
    op.drop_table("extraction_warnings", schema="staging")
    op.drop_table("extracted_facts", schema="staging")
    op.drop_table("extracted_tables", schema="staging")
    op.drop_table("extracted_text_blocks", schema="staging")
    op.drop_table("source_evidence", schema="staging")
    op.drop_table("extraction_jobs", schema="staging")
