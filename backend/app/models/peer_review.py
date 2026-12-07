from datetime import datetime, timezone
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PeerReviewerProfile(Base):
    __tablename__ = "peer_reviewer_profiles"
    __table_args__ = (
        CheckConstraint(
            "highway_bridge_experience_years >= 0",
            name="experience_nonnegative",
        ),
        CheckConstraint(
            "qualification_status IN ('PENDING', 'VERIFIED', 'REJECTED')",
            name="qualification_status_valid",
        ),
        {"schema": "staging"},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "core.user_roles.user_id",
            ondelete="CASCADE",
            name="fk_peer_profile_user",
        ),
        primary_key=True,
    )
    rank_or_equivalent: Mapped[str] = mapped_column(String(128), nullable=False)
    retired_government_officer: Mapped[bool] = mapped_column(Boolean, nullable=False)
    highway_bridge_experience_years: Mapped[int] = mapped_column(Integer, nullable=False)
    qualification_status: Mapped[str] = mapped_column(
        String(16), default="PENDING", nullable=False, index=True
    )
    qualification_reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey(
            "core.user_roles.user_id",
            ondelete="SET NULL",
            name="fk_peer_profile_reviewed_by",
        ),
        nullable=True,
    )
    qualification_review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    qualification_reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class PeerReviewAssignment(Base):
    __tablename__ = "peer_review_assignments"
    __table_args__ = (
        UniqueConstraint(
            "submission_id",
            "reviewer_user_id",
            name="uq_peer_review_submission_reviewer",
        ),
        CheckConstraint(
            "status IN ('ASSIGNED', 'IN_PROGRESS', 'SUBMITTED', 'CONFLICT_REPORTED')",
            name="assignment_status_valid",
        ),
        {"schema": "staging"},
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    submission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "core.submissions.id",
            ondelete="CASCADE",
            name="fk_peer_assignment_submission",
        ),
        nullable=False,
        index=True,
    )
    reviewer_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "staging.peer_reviewer_profiles.user_id",
            ondelete="RESTRICT",
            name="fk_peer_assignment_reviewer",
        ),
        nullable=False,
        index=True,
    )
    assigned_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "core.user_roles.user_id",
            ondelete="RESTRICT",
            name="fk_peer_assignment_admin",
        ),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(24), default="ASSIGNED", nullable=False, index=True
    )
    has_conflict_of_interest: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    involved_in_dpr_preparation: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    independence_declaration: Mapped[str | None] = mapped_column(Text, nullable=True)
    declared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class PeerReviewChecklistItem(Base):
    __tablename__ = "peer_review_checklist_items"
    __table_args__ = (
        UniqueConstraint(
            "assignment_id",
            "check_id",
            name="uq_peer_review_assignment_check",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'PASS', 'REVIEW', 'NOT PROVIDED', "
            "'NOT VERIFIABLE', 'NOT APPLICABLE')",
            name="checklist_status_valid",
        ),
        {"schema": "staging"},
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "staging.peer_review_assignments.id",
            ondelete="CASCADE",
            name="fk_peer_check_item_assignment",
        ),
        nullable=False,
        index=True,
    )
    check_id: Mapped[str] = mapped_column(String(48), nullable=False)
    check_name: Mapped[str] = mapped_column(String(160), nullable=False)
    guidance: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False)
    observation: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_reference: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
