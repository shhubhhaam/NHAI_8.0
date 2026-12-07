"""Phase 7: Create knowledge.approved_document_chunks and knowledge.reference_standards.

Revision ID: 0006_phase7_knowledge
Revises: 0005_phase6_engineering
Create Date: 2026-12-04

"""
from typing import Sequence, Union

from alembic import op
from pgvector.sqlalchemy import Vector
import sqlalchemy as sa

revision: str = "0006_phase7_knowledge"
down_revision: Union[str, Sequence[str], None] = "0005_phase6_engineering"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "approved_document_chunks",
        sa.Column("chunk_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("source_block_id", sa.Uuid(), nullable=True),
        sa.Column("section_name", sa.String(length=255), nullable=True),
        sa.Column("page_start", sa.Integer(), nullable=True),
        sa.Column("page_end", sa.Integer(), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(1024), nullable=True),
        sa.Column("embedding_model", sa.String(length=128), nullable=False),
        sa.Column("embedding_version", sa.String(length=32), nullable=False),
        sa.Column("embedding_status", sa.String(length=32), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("approval_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["core.documents.id"], name=op.f("fk_approved_document_chunks_document_id_documents"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["core.projects.id"], name=op.f("fk_approved_document_chunks_project_id_projects"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submission_id"], ["core.submissions.id"], name=op.f("fk_approved_document_chunks_submission_id_submissions"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("chunk_id", name=op.f("pk_approved_document_chunks")),
        schema="knowledge",
    )
    op.create_index(op.f("ix_knowledge_approved_document_chunks_project_id"), "approved_document_chunks", ["project_id"], schema="knowledge")
    op.create_index(op.f("ix_knowledge_approved_document_chunks_document_id"), "approved_document_chunks", ["document_id"], schema="knowledge")
    op.create_index(op.f("ix_knowledge_approved_document_chunks_submission_id"), "approved_document_chunks", ["submission_id"], schema="knowledge")
    op.create_index(op.f("ix_knowledge_approved_document_chunks_source_block_id"), "approved_document_chunks", ["source_block_id"], schema="knowledge")
    op.create_index(op.f("ix_knowledge_approved_document_chunks_embedding_status"), "approved_document_chunks", ["embedding_status"], schema="knowledge")
    op.create_index(op.f("ix_knowledge_approved_document_chunks_content_hash"), "approved_document_chunks", ["content_hash"], schema="knowledge")
    op.create_index(op.f("ix_knowledge_approved_document_chunks_approval_status"), "approved_document_chunks", ["approval_status"], schema="knowledge")

    op.create_table(
        "reference_standards",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("standard_code", sa.String(length=64), nullable=False),
        sa.Column("edition", sa.String(length=64), nullable=True),
        sa.Column("clause_number", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(1024), nullable=True),
        sa.Column("embedding_model", sa.String(length=128), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reference_standards")),
        sa.UniqueConstraint("content_hash", name=op.f("uq_reference_standards_content_hash")),
        schema="knowledge",
    )
    op.create_index(op.f("ix_knowledge_reference_standards_standard_code"), "reference_standards", ["standard_code"], schema="knowledge")


def downgrade() -> None:
    op.drop_table("reference_standards", schema="knowledge")
    op.drop_table("approved_document_chunks", schema="knowledge")
