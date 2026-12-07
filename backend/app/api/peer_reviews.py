from datetime import datetime, timezone
from urllib.parse import quote
import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedUser, get_current_user, require_admin, require_reviewer
from app.database.session import get_db
from app.models.core import Document, Project, Submission, UserRole
from app.models.peer_review import (
    PeerReviewAssignment,
    PeerReviewChecklistItem,
    PeerReviewerProfile,
)
from app.schemas.peer_review import (
    PeerReviewAssignmentCreate,
    PeerReviewAssignmentDetail,
    PeerReviewAssignmentSummary,
    PeerReviewChecklistItemRead,
    PeerReviewChecklistItemUpdate,
    PeerReviewDeclarationRequest,
    PeerReviewDocumentRead,
    PeerReviewerProfileRead,
    PeerReviewerProfileUpsert,
    PeerReviewerQualificationReview,
    PeerReviewSubmissionRead,
)
from app.storage.base import StorageBackend
from app.storage.local import get_storage_backend

router = APIRouter(prefix="/api/peer-reviews", tags=["peer reviews"])

PEER_REVIEW_CRITERIA = (
    (
        "FUNCTIONAL_TECHNICAL",
        "Functional and technical requirements",
        "Check whether the project scope and functional/technical requirements are addressed, "
        "including the stated value-engineering considerations.",
    ),
    (
        "QUALITY_SAFETY",
        "Quality and road safety",
        "Review the DPR's quality provisions and road-safety considerations; record the source "
        "and any matter needing an engineer's decision.",
    ),
    (
        "ALIGNMENT_SITE",
        "Alignment and site suitability",
        "Check the proposed alignment and whether the design assumptions are supported by the "
        "reported site conditions and site-review evidence.",
    ),
    (
        "LAND_SCHEDULES",
        "Land schedules and availability",
        "Review land schedules, acquisition requirements, and stated land-availability evidence.",
    ),
    (
        "DRAINAGE",
        "Drainage adequacy",
        "Review drainage and cross-drainage proposals against the documented site and hydrology "
        "information; escalate engineering judgments.",
    ),
    (
        "DESIGN_SPECIFICATIONS",
        "Design and specifications",
        "Check that design details and specifications are documented, internally consistent, and "
        "appropriate to the stated project requirements.",
    ),
    (
        "MATERIAL_SOURCES",
        "Sources of materials",
        "Review whether proposed material sources and their supporting information are identified.",
    ),
    (
        "PROJECT_COST_UTILITY",
        "Project cost and utility shifting",
        "Review civil-work and utility-shifting costs and their traceability to the proposed scope "
        "and design features.",
    ),
    (
        "APPRAISAL_COST_BENEFIT",
        "Project appraisal and cost-benefit basis",
        "Review whether the DPR documents its project appraisal, alternatives, traffic basis, and "
        "cost-benefit assumptions; do not infer missing values.",
    ),
)

_ACTIVE_ASSIGNMENT_STATUSES = ("ASSIGNED", "IN_PROGRESS")
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _get_assignment_for_user(
    db: Session, assignment_id: uuid.UUID, user: AuthenticatedUser
) -> PeerReviewAssignment:
    statement = select(PeerReviewAssignment).where(PeerReviewAssignment.id == assignment_id)
    if user.role != "admin":
        statement = statement.where(PeerReviewAssignment.reviewer_user_id == user.user_id)
    assignment = db.scalar(statement)
    if assignment is None:
        raise HTTPException(status_code=404, detail="Peer-review assignment not found")
    return assignment


def _require_verified_peer_reviewer(db: Session, user_id: uuid.UUID) -> None:
    profile = db.get(PeerReviewerProfile, user_id)
    if profile is None or profile.qualification_status != "VERIFIED":
        raise HTTPException(
            status_code=403,
            detail="Your peer-review qualification is not currently verified.",
        )


def _assignment_summary(
    db: Session, assignment: PeerReviewAssignment
) -> PeerReviewAssignmentSummary:
    submission = db.get(Submission, assignment.submission_id)
    project = db.get(Project, submission.project_id) if submission else None
    reviewer_role = db.get(UserRole, assignment.reviewer_user_id)
    if submission is None or project is None or reviewer_role is None:
        raise HTTPException(status_code=404, detail="Peer-review assignment data not found")
    return PeerReviewAssignmentSummary(
        id=assignment.id,
        submission_id=submission.id,
        submission_code=submission.submission_code,
        submission_revision=submission.submission_revision,
        project_code=project.project_code,
        project_name=project.name,
        reviewer_user_id=assignment.reviewer_user_id,
        reviewer_email=reviewer_role.email,
        status=assignment.status,
        has_conflict_of_interest=assignment.has_conflict_of_interest,
        involved_in_dpr_preparation=assignment.involved_in_dpr_preparation,
        independence_declaration=assignment.independence_declaration,
        declared_at=assignment.declared_at,
        submitted_at=assignment.submitted_at,
        created_at=assignment.created_at,
    )


def _assignment_detail(
    db: Session, assignment: PeerReviewAssignment
) -> PeerReviewAssignmentDetail:
    summary = _assignment_summary(db, assignment)
    items = list(
        db.scalars(
            select(PeerReviewChecklistItem)
            .where(PeerReviewChecklistItem.assignment_id == assignment.id)
            .order_by(PeerReviewChecklistItem.check_id)
        )
    )
    documents = list(
        db.scalars(
            select(Document)
            .where(Document.submission_id == assignment.submission_id)
            .order_by(Document.document_code)
        )
    )
    return PeerReviewAssignmentDetail(
        **summary.model_dump(),
        items=[PeerReviewChecklistItemRead.model_validate(item) for item in items],
        documents=[
            PeerReviewDocumentRead(
                id=document.id,
                filename=document.filename,
                document_type=document.document_type,
                status=document.status,
                file_url=(
                    f"/api/peer-reviews/assignments/{assignment.id}/"
                    f"documents/{document.id}/file"
                ),
            )
            for document in documents
        ],
    )


def _profile_read(
    profile: PeerReviewerProfile, role: UserRole
) -> PeerReviewerProfileRead:
    return PeerReviewerProfileRead(
        user_id=profile.user_id,
        email=role.email,
        rank_or_equivalent=profile.rank_or_equivalent,
        retired_government_officer=profile.retired_government_officer,
        highway_bridge_experience_years=profile.highway_bridge_experience_years,
        qualification_status=profile.qualification_status,
        qualification_review_notes=profile.qualification_review_notes,
        qualification_reviewed_at=profile.qualification_reviewed_at,
    )


@router.get("/profile", response_model=PeerReviewerProfileRead | None)
def get_my_peer_reviewer_profile(
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> PeerReviewerProfileRead | None:
    profile = db.get(PeerReviewerProfile, user.user_id)
    role = db.get(UserRole, user.user_id)
    return _profile_read(profile, role) if profile and role else None


@router.put("/profile", response_model=PeerReviewerProfileRead)
def update_my_peer_reviewer_profile(
    payload: PeerReviewerProfileUpsert,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> PeerReviewerProfileRead:
    profile = db.get(PeerReviewerProfile, user.user_id)
    if profile is None:
        profile = PeerReviewerProfile(user_id=user.user_id, **payload.model_dump())
        db.add(profile)
    else:
        for field, value in payload.model_dump().items():
            setattr(profile, field, value)
        profile.qualification_status = "PENDING"
        profile.qualification_reviewed_by = None
        profile.qualification_review_notes = None
        profile.qualification_reviewed_at = None
    db.commit()
    db.refresh(profile)
    role = db.get(UserRole, user.user_id)
    if role is None:
        raise HTTPException(status_code=404, detail="Reviewer account not found")
    return _profile_read(profile, role)


@router.get("/reviewers", response_model=list[PeerReviewerProfileRead])
def list_peer_reviewer_profiles(
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(require_admin),
) -> list[PeerReviewerProfileRead]:
    records = db.execute(
        select(PeerReviewerProfile, UserRole)
        .join(UserRole, UserRole.user_id == PeerReviewerProfile.user_id)
        .order_by(PeerReviewerProfile.created_at)
    ).all()
    return [_profile_read(profile, role) for profile, role in records]


@router.patch(
    "/reviewers/{reviewer_user_id}/qualification",
    response_model=PeerReviewerProfileRead,
)
def review_peer_reviewer_qualification(
    reviewer_user_id: uuid.UUID,
    payload: PeerReviewerQualificationReview,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_admin),
) -> PeerReviewerProfileRead:
    profile = db.get(PeerReviewerProfile, reviewer_user_id)
    role = db.get(UserRole, reviewer_user_id)
    if profile is None or role is None:
        raise HTTPException(status_code=404, detail="Peer-reviewer profile not found")
    if payload.status == "VERIFIED" and (
        not profile.retired_government_officer
        or profile.highway_bridge_experience_years < 10
    ):
        raise HTTPException(
            status_code=422,
            detail=(
                "Verification requires a retired government officer with at least "
                "10 years of highway or bridge experience."
            ),
        )
    if payload.status == "REJECTED" and not (payload.notes or "").strip():
        raise HTTPException(
            status_code=422,
            detail="Provide a reason when rejecting reviewer qualification.",
        )

    profile.qualification_status = payload.status
    profile.qualification_reviewed_by = user.user_id
    profile.qualification_review_notes = payload.notes
    profile.qualification_reviewed_at = _now()
    db.commit()
    db.refresh(profile)
    return _profile_read(profile, role)


@router.get("/submissions", response_model=list[PeerReviewSubmissionRead])
def list_submissions_for_peer_review_assignment(
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(require_admin),
) -> list[PeerReviewSubmissionRead]:
    rows = db.execute(
        select(Submission, Project)
        .join(Project, Project.id == Submission.project_id)
        .order_by(Project.project_code, Submission.created_at.desc())
    ).all()
    return [
        PeerReviewSubmissionRead(
            id=submission.id,
            submission_code=submission.submission_code,
            submission_revision=submission.submission_revision,
            project_code=project.project_code,
            project_name=project.name,
            status=submission.status,
        )
        for submission, project in rows
    ]


@router.post(
    "/assignments",
    response_model=PeerReviewAssignmentDetail,
    status_code=status.HTTP_201_CREATED,
)
def create_peer_review_assignment(
    payload: PeerReviewAssignmentCreate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_admin),
) -> PeerReviewAssignmentDetail:
    profile = db.scalar(
        select(PeerReviewerProfile)
        .where(PeerReviewerProfile.user_id == payload.reviewer_user_id)
        .with_for_update()
    )
    reviewer_role = db.get(UserRole, payload.reviewer_user_id)
    if (
        profile is None
        or reviewer_role is None
        or reviewer_role.role != "reviewer"
        or profile.qualification_status != "VERIFIED"
    ):
        raise HTTPException(
            status_code=409,
            detail="Only reviewers with admin-verified qualifications can be assigned.",
        )

    submission_row = db.execute(
        select(Submission, Project)
        .join(Project, Project.id == Submission.project_id)
        .where(Submission.id == payload.submission_id)
    ).first()
    if submission_row is None:
        raise HTTPException(status_code=404, detail="Submission not found")
    submission, project = submission_row
    if project.owner_user_id == payload.reviewer_user_id:
        raise HTTPException(
            status_code=409,
            detail="The project owner cannot be assigned as its independent peer reviewer.",
        )

    existing_assignment = db.scalar(
        select(PeerReviewAssignment.id).where(
            PeerReviewAssignment.submission_id == submission.id,
            PeerReviewAssignment.reviewer_user_id == payload.reviewer_user_id,
        )
    )
    if existing_assignment:
        raise HTTPException(
            status_code=409,
            detail="This reviewer already has an assignment for the submission.",
        )
    active_count = db.scalar(
        select(func.count())
        .select_from(PeerReviewAssignment)
        .where(
            PeerReviewAssignment.reviewer_user_id == payload.reviewer_user_id,
            PeerReviewAssignment.status.in_(_ACTIVE_ASSIGNMENT_STATUSES),
        )
    )
    if (active_count or 0) >= 2:
        raise HTTPException(
            status_code=409,
            detail="A peer reviewer may have at most two active DPR assignments.",
        )

    assignment = PeerReviewAssignment(
        submission_id=submission.id,
        reviewer_user_id=payload.reviewer_user_id,
        assigned_by_user_id=user.user_id,
    )
    db.add(assignment)
    try:
        db.flush()
        db.add_all(
            PeerReviewChecklistItem(
                assignment_id=assignment.id,
                check_id=check_id,
                check_name=check_name,
                guidance=guidance,
                status="PENDING",
            )
            for check_id, check_name, guidance in PEER_REVIEW_CRITERIA
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This peer-review assignment could not be created.",
        ) from exc
    db.refresh(assignment)
    return _assignment_detail(db, assignment)


@router.get("/assignments", response_model=list[PeerReviewAssignmentSummary])
def list_peer_review_assignments(
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(get_current_user),
) -> list[PeerReviewAssignmentSummary]:
    statement = select(PeerReviewAssignment).order_by(
        PeerReviewAssignment.created_at.desc()
    )
    if user.role != "admin":
        statement = statement.where(PeerReviewAssignment.reviewer_user_id == user.user_id)
    return [_assignment_summary(db, assignment) for assignment in db.scalars(statement)]


@router.get("/assignments/{assignment_id}", response_model=PeerReviewAssignmentDetail)
def get_peer_review_assignment(
    assignment_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(get_current_user),
) -> PeerReviewAssignmentDetail:
    assignment = _get_assignment_for_user(db, assignment_id, user)
    return _assignment_detail(db, assignment)


@router.get("/assignments/{assignment_id}/documents/{document_id}/file")
def get_assigned_peer_review_document(
    assignment_id: uuid.UUID,
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    storage: StorageBackend = Depends(get_storage_backend),
    user: AuthenticatedUser = Depends(get_current_user),
) -> Response:
    assignment = _get_assignment_for_user(db, assignment_id, user)
    if user.role != "admin" and assignment.status not in {"IN_PROGRESS", "SUBMITTED"}:
        raise HTTPException(
            status_code=409,
            detail="Confirm independence before opening source documents.",
        )
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.submission_id == assignment.submission_id,
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found in this assignment")
    return Response(
        content=storage.read(document.storage_path),
        media_type=document.mime_type,
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(document.filename)}"
        },
    )


@router.post(
    "/assignments/{assignment_id}/declaration",
    response_model=PeerReviewAssignmentDetail,
)
def declare_peer_review_independence(
    assignment_id: uuid.UUID,
    payload: PeerReviewDeclarationRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> PeerReviewAssignmentDetail:
    assignment = _get_assignment_for_user(db, assignment_id, user)
    if assignment.status in {"SUBMITTED", "CONFLICT_REPORTED"}:
        raise HTTPException(status_code=409, detail="This assignment is locked.")
    _require_verified_peer_reviewer(db, user.user_id)

    assignment.has_conflict_of_interest = payload.has_conflict_of_interest
    assignment.involved_in_dpr_preparation = payload.involved_in_dpr_preparation
    assignment.independence_declaration = payload.independence_declaration.strip()
    assignment.declared_at = _now()
    assignment.status = (
        "CONFLICT_REPORTED"
        if payload.has_conflict_of_interest or payload.involved_in_dpr_preparation
        else "IN_PROGRESS"
    )
    db.commit()
    db.refresh(assignment)
    return _assignment_detail(db, assignment)


@router.patch(
    "/assignments/{assignment_id}/items/{item_id}",
    response_model=PeerReviewAssignmentDetail,
)
def update_peer_review_checklist_item(
    assignment_id: uuid.UUID,
    item_id: uuid.UUID,
    payload: PeerReviewChecklistItemUpdate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> PeerReviewAssignmentDetail:
    assignment = _get_assignment_for_user(db, assignment_id, user)
    _require_verified_peer_reviewer(db, user.user_id)
    if (
        assignment.status != "IN_PROGRESS"
        or assignment.has_conflict_of_interest is not False
        or assignment.involved_in_dpr_preparation is not False
    ):
        raise HTTPException(
            status_code=409,
            detail="Confirm independence before editing the peer-review checklist.",
        )
    if payload.status in {"PASS", "REVIEW"} and not (payload.evidence_reference or "").strip():
        raise HTTPException(
            status_code=422,
            detail="Pass and review findings require a source evidence reference.",
        )

    item = db.scalar(
        select(PeerReviewChecklistItem).where(
            PeerReviewChecklistItem.id == item_id,
            PeerReviewChecklistItem.assignment_id == assignment.id,
        )
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Peer-review checklist item not found")
    item.status = payload.status
    item.observation = payload.observation.strip()
    item.evidence_reference = (
        payload.evidence_reference.strip() if payload.evidence_reference else None
    )
    db.commit()
    db.refresh(assignment)
    return _assignment_detail(db, assignment)


@router.post(
    "/assignments/{assignment_id}/submit",
    response_model=PeerReviewAssignmentDetail,
)
def submit_peer_review(
    assignment_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> PeerReviewAssignmentDetail:
    assignment = _get_assignment_for_user(db, assignment_id, user)
    if (
        assignment.status != "IN_PROGRESS"
        or assignment.has_conflict_of_interest is not False
        or assignment.involved_in_dpr_preparation is not False
    ):
        raise HTTPException(
            status_code=409,
            detail="An independent, conflict-free declaration is required before submission.",
        )
    profile = db.get(PeerReviewerProfile, user.user_id)
    if profile is None or profile.qualification_status != "VERIFIED":
        raise HTTPException(
            status_code=409,
            detail="Your peer-review qualification must remain verified through sign-off.",
        )
    items = list(
        db.scalars(
            select(PeerReviewChecklistItem).where(
                PeerReviewChecklistItem.assignment_id == assignment.id
            )
        )
    )
    if not items or any(item.status == "PENDING" for item in items):
        raise HTTPException(
            status_code=409,
            detail="Complete every peer-review checklist item before submitting.",
        )
    if any(
        item.status in {"PASS", "REVIEW"}
        and not (item.evidence_reference or "").strip()
        for item in items
    ):
        raise HTTPException(
            status_code=409,
            detail="Every pass or review finding must include a source evidence reference.",
        )
    assignment.status = "SUBMITTED"
    assignment.submitted_at = _now()
    db.commit()
    db.refresh(assignment)
    return _assignment_detail(db, assignment)
