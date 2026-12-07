"""Phase 8: Create verification.rules, verification.results, and verification.evidence.

Revision ID: 0007_phase8_verification
Revises: 0006_phase7_knowledge
Create Date: 2026-12-04

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007_phase8_verification"
down_revision: Union[str, Sequence[str], None] = "0006_phase7_knowledge"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("check_id", sa.String(length=32), nullable=False),
        sa.Column("check_name", sa.String(length=255), nullable=False),
        sa.Column("category", sa.String(length=128), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("default_severity", sa.String(length=32), nullable=False),
        sa.Column("method", sa.String(length=64), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rules")),
        schema="verification",
    )
    op.create_index(op.f("ix_verification_rules_check_id"), "rules", ["check_id"], unique=True, schema="verification")

    op.create_table(
        "results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("check_id", sa.String(length=32), nullable=False),
        sa.Column("check_name", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("observation", sa.Text(), nullable=False),
        sa.Column("expected_requirement", sa.Text(), nullable=False),
        sa.Column("observed_value", sa.Text(), nullable=False),
        sa.Column("expected_value", sa.Text(), nullable=False),
        sa.Column("method", sa.String(length=64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("assumptions", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.Column("requires_engineer_review", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["core.projects.id"], name=op.f("fk_results_project_id_projects"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submission_id"], ["core.submissions.id"], name=op.f("fk_results_submission_id_submissions"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_results")),
        schema="verification",
    )
    op.create_index(op.f("ix_verification_results_project_id"), "results", ["project_id"], schema="verification")
    op.create_index(op.f("ix_verification_results_submission_id"), "results", ["submission_id"], schema="verification")
    op.create_index(op.f("ix_verification_results_check_id"), "results", ["check_id"], schema="verification")
    op.create_index(op.f("ix_verification_results_status"), "results", ["status"], schema="verification")
    op.create_index(op.f("ix_verification_results_severity"), "results", ["severity"], schema="verification")

    op.create_table(
        "evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("result_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("source_evidence_id", sa.Uuid(), nullable=True),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("page", sa.String(length=64), nullable=True),
        sa.Column("section_or_drawing", sa.String(length=255), nullable=True),
        sa.Column("quote_or_data", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["core.documents.id"], name=op.f("fk_evidence_document_id_documents"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["result_id"], ["verification.results.id"], name=op.f("fk_evidence_result_id_results"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evidence")),
        schema="verification",
    )
    op.create_index(op.f("ix_verification_evidence_result_id"), "evidence", ["result_id"], schema="verification")


def downgrade() -> None:
    op.drop_table("evidence", schema="verification")
    op.drop_table("results", schema="verification")
    op.drop_table("rules", schema="verification")
