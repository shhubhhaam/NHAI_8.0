"""Phase 1: Create schemas and core registry tables.

Revision ID: 0001_phase1_core
Revises:
Create Date: 2026-12-02

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0001_phase1_core"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create logical schemas for two-stage ingestion & verification
    for schema_name in ("core", "staging", "engineering", "knowledge", "verification"):
        op.execute(f"CREATE SCHEMA IF NOT EXISTS {schema_name}")

    # Enable pgvector and postgis when privileges allow (on Supabase, can also be enabled in Dashboard)
    op.execute(
        """
        DO $$
        BEGIN
            CREATE EXTENSION IF NOT EXISTS vector;
        EXCEPTION
            WHEN insufficient_privilege OR undefined_file THEN NULL;
        END
        $$;
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            CREATE EXTENSION IF NOT EXISTS postgis;
        EXCEPTION
            WHEN insufficient_privilege OR undefined_file THEN NULL;
        END
        $$;
        """
    )

    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("highway_number", sa.String(length=64), nullable=True),
        sa.Column("state", sa.String(length=128), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
        schema="core",
    )
    op.create_index(
        op.f("ix_core_projects_project_code"),
        "projects",
        ["project_code"],
        unique=True,
        schema="core",
    )

    op.create_table(
        "submissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("submission_code", sa.String(length=64), nullable=False),
        sa.Column("submission_revision", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["core.projects.id"],
            name=op.f("fk_submissions_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_submissions")),
        sa.UniqueConstraint(
            "project_id",
            "submission_code",
            "submission_revision",
            name="uq_submission_project_code_revision",
        ),
        schema="core",
    )
    op.create_index(
        op.f("ix_core_submissions_project_id"),
        "submissions",
        ["project_id"],
        unique=False,
        schema="core",
    )
    op.create_index(
        op.f("ix_core_submissions_status"),
        "submissions",
        ["status"],
        unique=False,
        schema="core",
    )

    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("document_code", sa.String(length=64), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("document_type", sa.String(length=64), nullable=False),
        sa.Column("classification_confidence", sa.Float(), nullable=True),
        sa.Column("classification_method", sa.String(length=64), nullable=True),
        sa.Column("file_hash", sa.String(length=64), nullable=False),
        sa.Column("file_size", sa.BigInteger(), nullable=False),
        sa.Column("extension", sa.String(length=32), nullable=False),
        sa.Column("mime_type", sa.String(length=128), nullable=False),
        sa.Column("storage_path", sa.String(length=512), nullable=False),
        sa.Column("is_duplicate", sa.Boolean(), nullable=False),
        sa.Column("duplicate_of_document_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["duplicate_of_document_id"],
            ["core.documents.id"],
            name=op.f("fk_documents_duplicate_of_document_id_documents"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["core.projects.id"],
            name=op.f("fk_documents_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["submission_id"],
            ["core.submissions.id"],
            name=op.f("fk_documents_submission_id_submissions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
        sa.UniqueConstraint("storage_path", name=op.f("uq_documents_storage_path")),
        schema="core",
    )
    op.create_index(
        op.f("ix_core_documents_document_code"),
        "documents",
        ["document_code"],
        unique=False,
        schema="core",
    )
    op.create_index(
        op.f("ix_core_documents_document_type"),
        "documents",
        ["document_type"],
        unique=False,
        schema="core",
    )
    op.create_index(
        op.f("ix_core_documents_file_hash"),
        "documents",
        ["file_hash"],
        unique=False,
        schema="core",
    )
    op.create_index(
        op.f("ix_core_documents_project_id"),
        "documents",
        ["project_id"],
        unique=False,
        schema="core",
    )
    op.create_index(
        op.f("ix_core_documents_status"),
        "documents",
        ["status"],
        unique=False,
        schema="core",
    )
    op.create_index(
        op.f("ix_core_documents_submission_id"),
        "documents",
        ["submission_id"],
        unique=False,
        schema="core",
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_core_documents_submission_id"), table_name="documents", schema="core")
    op.drop_index(op.f("ix_core_documents_status"), table_name="documents", schema="core")
    op.drop_index(op.f("ix_core_documents_project_id"), table_name="documents", schema="core")
    op.drop_index(op.f("ix_core_documents_file_hash"), table_name="documents", schema="core")
    op.drop_index(op.f("ix_core_documents_document_type"), table_name="documents", schema="core")
    op.drop_index(op.f("ix_core_documents_document_code"), table_name="documents", schema="core")
    op.drop_table("documents", schema="core")

    op.drop_index(op.f("ix_core_submissions_status"), table_name="submissions", schema="core")
    op.drop_index(op.f("ix_core_submissions_project_id"), table_name="submissions", schema="core")
    op.drop_table("submissions", schema="core")

    op.drop_index(op.f("ix_core_projects_project_code"), table_name="projects", schema="core")
    op.drop_table("projects", schema="core")

    for schema_name in ("verification", "knowledge", "engineering", "staging", "core"):
        op.execute(f"DROP SCHEMA IF EXISTS {schema_name}")
