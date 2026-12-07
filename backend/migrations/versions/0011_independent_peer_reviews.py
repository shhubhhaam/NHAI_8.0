"""Add independent peer-review profiles, assignments, and checklist results.

Revision ID: 0011_independent_peer_reviews
Revises: 0010_supabase_user_roles
Create Date: 2026-12-10

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0011_independent_peer_reviews"
down_revision: Union[str, Sequence[str], None] = "0010_supabase_user_roles"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "peer_reviewer_profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("rank_or_equivalent", sa.String(length=128), nullable=False),
        sa.Column("retired_government_officer", sa.Boolean(), nullable=False),
        sa.Column("highway_bridge_experience_years", sa.Integer(), nullable=False),
        sa.Column(
            "qualification_status",
            sa.String(length=16),
            server_default="PENDING",
            nullable=False,
        ),
        sa.Column("qualification_reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("qualification_review_notes", sa.Text(), nullable=True),
        sa.Column("qualification_reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "highway_bridge_experience_years >= 0",
            name=op.f("ck_peer_reviewer_profiles_experience_nonnegative"),
        ),
        sa.CheckConstraint(
            "qualification_status IN ('PENDING', 'VERIFIED', 'REJECTED')",
            name=op.f("ck_peer_reviewer_profiles_qualification_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["qualification_reviewed_by"],
            ["core.user_roles.user_id"],
            name=op.f("fk_peer_profile_reviewed_by"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["core.user_roles.user_id"],
            name=op.f("fk_peer_profile_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "user_id", name=op.f("pk_peer_reviewer_profiles")
        ),
        schema="staging",
    )
    op.create_index(
        op.f("ix_staging_peer_reviewer_profiles_qualification_status"),
        "peer_reviewer_profiles",
        ["qualification_status"],
        unique=False,
        schema="staging",
    )
    op.create_table(
        "peer_review_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("reviewer_user_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="ASSIGNED", nullable=False),
        sa.Column("has_conflict_of_interest", sa.Boolean(), nullable=True),
        sa.Column("involved_in_dpr_preparation", sa.Boolean(), nullable=True),
        sa.Column("independence_declaration", sa.Text(), nullable=True),
        sa.Column("declared_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('ASSIGNED', 'IN_PROGRESS', 'SUBMITTED', 'CONFLICT_REPORTED')",
            name=op.f("ck_peer_review_assignments_assignment_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by_user_id"],
            ["core.user_roles.user_id"],
            name=op.f("fk_peer_assignment_admin"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_user_id"],
            ["staging.peer_reviewer_profiles.user_id"],
            name=op.f("fk_peer_assignment_reviewer"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["submission_id"],
            ["core.submissions.id"],
            name=op.f("fk_peer_assignment_submission"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_peer_review_assignments")),
        sa.UniqueConstraint(
            "submission_id",
            "reviewer_user_id",
            name="uq_peer_review_submission_reviewer",
        ),
        schema="staging",
    )
    op.create_index(
        op.f("ix_staging_peer_review_assignments_reviewer_user_id"),
        "peer_review_assignments",
        ["reviewer_user_id"],
        unique=False,
        schema="staging",
    )
    op.create_index(
        op.f("ix_staging_peer_review_assignments_status"),
        "peer_review_assignments",
        ["status"],
        unique=False,
        schema="staging",
    )
    op.create_index(
        op.f("ix_staging_peer_review_assignments_submission_id"),
        "peer_review_assignments",
        ["submission_id"],
        unique=False,
        schema="staging",
    )
    op.create_table(
        "peer_review_checklist_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("assignment_id", sa.Uuid(), nullable=False),
        sa.Column("check_id", sa.String(length=48), nullable=False),
        sa.Column("check_name", sa.String(length=160), nullable=False),
        sa.Column("guidance", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="PENDING", nullable=False),
        sa.Column("observation", sa.Text(), nullable=True),
        sa.Column("evidence_reference", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('PENDING', 'PASS', 'REVIEW', 'NOT PROVIDED', "
            "'NOT VERIFIABLE', 'NOT APPLICABLE')",
            name=op.f("ck_peer_review_checklist_items_checklist_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["assignment_id"],
            ["staging.peer_review_assignments.id"],
            name=op.f("fk_peer_check_item_assignment"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "id", name=op.f("pk_peer_review_checklist_items")
        ),
        sa.UniqueConstraint(
            "assignment_id",
            "check_id",
            name="uq_peer_review_assignment_check",
        ),
        schema="staging",
    )
    op.create_index(
        op.f("ix_staging_peer_review_checklist_items_assignment_id"),
        "peer_review_checklist_items",
        ["assignment_id"],
        unique=False,
        schema="staging",
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_staging_peer_review_checklist_items_assignment_id"),
        table_name="peer_review_checklist_items",
        schema="staging",
    )
    op.drop_table("peer_review_checklist_items", schema="staging")
    op.drop_index(
        op.f("ix_staging_peer_review_assignments_submission_id"),
        table_name="peer_review_assignments",
        schema="staging",
    )
    op.drop_index(
        op.f("ix_staging_peer_review_assignments_status"),
        table_name="peer_review_assignments",
        schema="staging",
    )
    op.drop_index(
        op.f("ix_staging_peer_review_assignments_reviewer_user_id"),
        table_name="peer_review_assignments",
        schema="staging",
    )
    op.drop_table("peer_review_assignments", schema="staging")
    op.drop_index(
        op.f("ix_staging_peer_reviewer_profiles_qualification_status"),
        table_name="peer_reviewer_profiles",
        schema="staging",
    )
    op.drop_table("peer_reviewer_profiles", schema="staging")
