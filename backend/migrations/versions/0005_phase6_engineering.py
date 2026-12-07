"""Phase 6: Create production engineering schema tables.

Revision ID: 0005_phase6_engineering
Revises: 0004_phase5_reviews
Create Date: 2026-12-04

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_phase6_engineering"
down_revision: Union[str, Sequence[str], None] = "0004_phase5_reviews"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _add_common_cols() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "pavement_records",
        *_add_common_cols(),
        sa.Column("source_fact_id", sa.Uuid(), nullable=False),
        sa.Column("parameter", sa.String(length=64), nullable=False),
        sa.Column("layer_name", sa.String(length=64), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(length=32), nullable=False),
        sa.Column("original_value", sa.Text(), nullable=False),
        sa.Column("source_page", sa.Integer(), nullable=True),
        sa.Column("publication_version", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("approval_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["core.projects.id"], name=op.f("fk_pavement_records_project_id_projects"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submission_id"], ["core.submissions.id"], name=op.f("fk_pavement_records_submission_id_submissions"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["core.documents.id"], name=op.f("fk_pavement_records_document_id_documents"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pavement_records")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_pavement_records_idempotency_key")),
        schema="engineering",
    )

    op.create_table(
        "traffic_records",
        *_add_common_cols(),
        sa.Column("source_fact_id", sa.Uuid(), nullable=False),
        sa.Column("vehicle_category", sa.String(length=64), nullable=False),
        sa.Column("traffic_volume", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(length=32), nullable=False),
        sa.Column("original_value", sa.Text(), nullable=False),
        sa.Column("source_page", sa.Integer(), nullable=True),
        sa.Column("publication_version", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("approval_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["core.projects.id"], name=op.f("fk_traffic_records_project_id_projects"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submission_id"], ["core.submissions.id"], name=op.f("fk_traffic_records_submission_id_submissions"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["core.documents.id"], name=op.f("fk_traffic_records_document_id_documents"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_traffic_records")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_traffic_records_idempotency_key")),
        schema="engineering",
    )

    op.create_table(
        "chainage_sections",
        *_add_common_cols(),
        sa.Column("source_fact_id", sa.Uuid(), nullable=False),
        sa.Column("start_chainage_original", sa.String(length=64), nullable=False),
        sa.Column("start_chainage_m", sa.Integer(), nullable=False),
        sa.Column("end_chainage_original", sa.String(length=64), nullable=False),
        sa.Column("end_chainage_m", sa.Integer(), nullable=False),
        sa.Column("alignment_reference", sa.String(length=32), nullable=False),
        sa.Column("source_page", sa.Integer(), nullable=True),
        sa.Column("publication_version", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("approval_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["core.projects.id"], name=op.f("fk_chainage_sections_project_id_projects"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submission_id"], ["core.submissions.id"], name=op.f("fk_chainage_sections_submission_id_submissions"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["core.documents.id"], name=op.f("fk_chainage_sections_document_id_documents"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chainage_sections")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_chainage_sections_idempotency_key")),
        schema="engineering",
    )

    op.create_table(
        "structures",
        *_add_common_cols(),
        sa.Column("source_fact_id", sa.Uuid(), nullable=False),
        sa.Column("structure_type", sa.String(length=64), nullable=False),
        sa.Column("chainage_original", sa.String(length=64), nullable=False),
        sa.Column("chainage_m", sa.Integer(), nullable=False),
        sa.Column("span_m", sa.Float(), nullable=True),
        sa.Column("width_m", sa.Float(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("source_page", sa.Integer(), nullable=True),
        sa.Column("publication_version", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("approval_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["core.projects.id"], name=op.f("fk_structures_project_id_projects"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submission_id"], ["core.submissions.id"], name=op.f("fk_structures_submission_id_submissions"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["core.documents.id"], name=op.f("fk_structures_document_id_documents"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_structures")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_structures_idempotency_key")),
        schema="engineering",
    )

    op.create_table(
        "boq_items",
        *_add_common_cols(),
        sa.Column("source_fact_id", sa.Uuid(), nullable=False),
        sa.Column("item_code", sa.String(length=64), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("quantity", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(length=32), nullable=False),
        sa.Column("rate_inr", sa.Float(), nullable=True),
        sa.Column("amount_inr", sa.Float(), nullable=True),
        sa.Column("source_page", sa.Integer(), nullable=True),
        sa.Column("publication_version", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("approval_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["core.projects.id"], name=op.f("fk_boq_items_project_id_projects"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submission_id"], ["core.submissions.id"], name=op.f("fk_boq_items_submission_id_submissions"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["core.documents.id"], name=op.f("fk_boq_items_document_id_documents"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_boq_items")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_boq_items_idempotency_key")),
        schema="engineering",
    )

    op.create_table(
        "spatial_features",
        *_add_common_cols(),
        sa.Column("source_geometry_id", sa.Uuid(), nullable=False),
        sa.Column("feature_name", sa.String(length=255), nullable=True),
        sa.Column("geometry_type", sa.String(length=64), nullable=False),
        sa.Column("wkt", sa.Text(), nullable=False),
        sa.Column("srid", sa.Integer(), nullable=False),
        sa.Column("properties", sa.JSON(), nullable=True),
        sa.Column("publication_version", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("approval_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["core.projects.id"], name=op.f("fk_spatial_features_project_id_projects"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["submission_id"], ["core.submissions.id"], name=op.f("fk_spatial_features_submission_id_submissions"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["core.documents.id"], name=op.f("fk_spatial_features_document_id_documents"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spatial_features")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_spatial_features_idempotency_key")),
        schema="engineering",
    )

    # Add PostGIS geometry column & spatial index on spatial_features when PostGIS is available
    op.execute(
        """
        DO $$
        BEGIN
            ALTER TABLE engineering.spatial_features ADD COLUMN IF NOT EXISTS geom geometry(Geometry, 4326);
            CREATE INDEX IF NOT EXISTS ix_engineering_spatial_features_geom ON engineering.spatial_features USING GIST (geom);
        EXCEPTION
            WHEN undefined_object OR insufficient_privilege THEN NULL;
        END
        $$;
        """
    )


def downgrade() -> None:
    for tbl in (
        "spatial_features",
        "boq_items",
        "structures",
        "chainage_sections",
        "traffic_records",
        "pavement_records",
    ):
        op.drop_table(tbl, schema="engineering")
