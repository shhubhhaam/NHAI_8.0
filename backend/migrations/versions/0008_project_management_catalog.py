"""Add a database-backed document category catalog.

Revision ID: 0008_project_management_catalog
Revises: 0007_phase8_verification
Create Date: 2026-12-05

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0008_project_management_catalog"
down_revision: Union[str, Sequence[str], None] = "0007_phase8_verification"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_CATEGORIES = (
    ("MAIN_DPR", "Main DPR", 10),
    ("PAVEMENT_REPORT", "Pavement report", 20),
    ("TRAFFIC_REPORT", "Traffic report", 30),
    ("SCHEDULE_A", "Schedule A", 40),
    ("SCHEDULE_B", "Schedule B", 50),
    ("SCHEDULE_C", "Schedule C", 60),
    ("SCHEDULE_D", "Schedule D", 70),
    ("CURVE_REPORT", "Curve report", 80),
    ("ALIGNMENT", "Alignment", 90),
    ("ENGINEERING_DRAWING", "Engineering drawing", 100),
    ("TYPICAL_CROSS_SECTION", "Typical cross-section", 110),
    ("BOQ_ESTIMATE", "BOQ estimate", 120),
    ("PATSC_PRESENTATION", "PATSC presentation", 130),
    ("GEOTECH_INVESTIGATION", "Geotechnical investigation", 140),
    ("HYDROLOGY_DRAINAGE", "Hydrology and drainage", 150),
    ("ROAD_SAFETY_AUDIT", "Road safety audit", 160),
    ("ENVIRONMENT_FOREST", "Environment and forest", 170),
    ("UNCLASSIFIED", "Unclassified", 180),
)


def upgrade() -> None:
    op.create_table(
        "document_categories",
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("label", sa.String(length=128), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_document_categories")),
        schema="core",
    )
    categories = sa.table(
        "document_categories",
        sa.column("code", sa.String(length=64)),
        sa.column("label", sa.String(length=128)),
        sa.column("sort_order", sa.Integer()),
        sa.column("is_active", sa.Boolean()),
        schema="core",
    )
    op.bulk_insert(
        categories,
        [
            {"code": code, "label": label, "sort_order": order, "is_active": True}
            for code, label, order in _CATEGORIES
        ],
    )


def downgrade() -> None:
    op.drop_table("document_categories", schema="core")
