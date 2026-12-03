import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.core import Project, Submission
from app.schemas.core import ProjectCreate, ProjectRead, SubmissionCreate, SubmissionRead

router = APIRouter(prefix="/api", tags=["projects & submissions"])


@router.post("/projects", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)) -> Project:
    """Create a new highway DPR project."""
    project = Project(
        project_code=payload.project_code,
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
def list_projects(db: Session = Depends(get_db)) -> list[Project]:
    """List all registered projects."""
    return list(db.scalars(select(Project).order_by(Project.created_at.desc())))


@router.get("/projects/{project_id}", response_model=ProjectRead)
def get_project(project_id: uuid.UUID, db: Session = Depends(get_db)) -> Project:
    """Fetch project details by ID."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.post("/submissions", response_model=SubmissionRead, status_code=status.HTTP_201_CREATED)
def create_submission(payload: SubmissionCreate, db: Session = Depends(get_db)) -> Submission:
    """Create a new DPR submission revision under a project."""
    project = db.get(Project, payload.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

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
