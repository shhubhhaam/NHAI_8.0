import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthenticatedUser,
    get_current_user,
    get_project_for_user,
    require_reviewer,
)
from app.database.session import get_db
from app.models.core import Document, Project, Submission
from app.schemas.core import (
    ProjectCreate,
    ProjectDeleteResult,
    ProjectRead,
    ProjectSubmissionRead,
    ProjectUpdate,
    SubmissionCreate,
    SubmissionRead,
)
from app.storage.base import StorageBackend
from app.storage.local import get_storage_backend

router = APIRouter(prefix="/api", tags=["projects & submissions"])
logger = logging.getLogger(__name__)


@router.post("/projects", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> Project:
    """Create a new highway DPR project."""
    project = Project(
        project_code=payload.project_code,
        owner_user_id=user.user_id,
        name=payload.name,
        highway_number=payload.highway_number,
        state=payload.state,
        description=payload.description,
    )
    db.add(project)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Project with code '{payload.project_code}' already exists.",
        ) from exc
    db.refresh(project)
    return project


@router.get("/projects", response_model=list[ProjectRead])
def list_projects(
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(get_current_user),
) -> list[Project]:
    """List all projects for admins, or only the signed-in reviewer's projects."""
    statement = select(Project).order_by(Project.created_at.desc())
    if user.role != "admin":
        statement = statement.where(Project.owner_user_id == user.user_id)
    return list(db.scalars(statement))


@router.patch("/projects/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> Project:
    """Update project details."""
    project = get_project_for_user(db, project_id, user)

    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="Provide at least one project field to update")
    if "name" in updates and updates["name"] is None:
        raise HTTPException(status_code=422, detail="Project name cannot be empty")
    if any(
        field in updates and isinstance(updates[field], str) and not updates[field].strip()
        for field in ("project_code", "name")
    ):
        raise HTTPException(
            status_code=422,
            detail="Project code and name cannot be empty",
        )

    project_code = updates.get("project_code", project.project_code)
    for field, value in updates.items():
        setattr(project, field, value.strip() if isinstance(value, str) else value)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Project with code '{project_code}' already exists.",
        ) from exc
    db.refresh(project)
    return project


@router.get(
    "/projects/{project_id}/submissions",
    response_model=list[ProjectSubmissionRead],
)
def list_project_submissions(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(get_current_user),
) -> list[ProjectSubmissionRead]:
    """List a project's submissions with database-derived document counts."""
    get_project_for_user(db, project_id, user)

    rows = db.execute(
        select(Submission, func.count(Document.id).label("document_count"))
        .outerjoin(Document, Document.submission_id == Submission.id)
        .where(Submission.project_id == project_id)
        .group_by(Submission.id)
        .order_by(Submission.created_at.desc())
    ).all()
    return [
        ProjectSubmissionRead(
            **SubmissionRead.model_validate(submission).model_dump(),
            document_count=document_count,
        )
        for submission, document_count in rows
    ]


@router.delete(
    "/projects/{project_id}",
    response_model=ProjectDeleteResult,
)
def delete_project(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    storage: StorageBackend = Depends(get_storage_backend),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> ProjectDeleteResult:
    """Delete a project and cascade its submissions, documents, and uploaded files."""
    project = get_project_for_user(db, project_id, user)

    submission_count = db.scalar(
        select(func.count(Submission.id)).where(Submission.project_id == project_id)
    ) or 0
    document_paths = list(
        db.scalars(select(Document.storage_path).where(Document.project_id == project_id))
    )
    db.delete(project)
    db.commit()

    deleted_files = 0
    cleanup_pending = False
    for storage_path in document_paths:
        try:
            if storage.exists(storage_path):
                storage.delete(storage_path)
                deleted_files += 1
        except OSError:
            cleanup_pending = True
            logger.exception(
                "Project %s was deleted, but a stored document could not be removed",
                project_id,
            )

    return ProjectDeleteResult(
        project_id=project_id,
        deleted_submissions=submission_count,
        deleted_documents=len(document_paths),
        deleted_files=deleted_files,
        cleanup_pending=cleanup_pending,
    )


@router.get("/projects/{project_id}", response_model=ProjectRead)
def get_project(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(get_current_user),
) -> Project:
    """Fetch project details by ID."""
    return get_project_for_user(db, project_id, user)


@router.post("/submissions", response_model=SubmissionRead, status_code=status.HTTP_201_CREATED)
def create_submission(
    payload: SubmissionCreate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> Submission:
    """Create a new DPR submission revision under a project."""
    project = get_project_for_user(db, payload.project_id, user)

    submission = Submission(
        project_id=payload.project_id,
        submission_code=payload.submission_code,
        submission_revision=payload.submission_revision,
        notes=payload.notes,
        status="EXTRACTION_PENDING",
    )
    db.add(submission)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Submission '{payload.submission_code}' revision "
                f"'{payload.submission_revision}' already exists for this project."
            ),
        ) from exc
    db.refresh(submission)
    return submission
