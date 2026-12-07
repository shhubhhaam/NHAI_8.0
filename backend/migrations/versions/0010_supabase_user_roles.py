"""Add application roles and project ownership for Supabase Auth users.

Revision ID: 0010_supabase_user_roles
Revises: 0009_extraction_batches
Create Date: 2026-12-06

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0010_supabase_user_roles"
down_revision: Union[str, Sequence[str], None] = "0009_extraction_batches"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_roles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('reviewer', 'admin')",
            name=op.f("ck_user_roles_valid_user_role"),
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user_roles")),
        schema="core",
    )
    op.add_column(
        "projects",
        sa.Column("owner_user_id", sa.Uuid(), nullable=True),
        schema="core",
    )
    op.create_index(
        op.f("ix_core_projects_owner_user_id"),
        "projects",
        ["owner_user_id"],
        unique=False,
        schema="core",
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_core_projects_owner_user_id"),
        table_name="projects",
        schema="core",
    )
    op.drop_column("projects", "owner_user_id", schema="core")
    op.drop_table("user_roles", schema="core")
