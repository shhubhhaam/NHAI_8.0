import uuid

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedUser, get_submission_for_user, require_reviewer
from app.database.session import get_db
from app.ingestion.publishing.publisher import publish_approved_submission

router = APIRouter(prefix="/api/submissions", tags=["publishing"])


class PublishResponse(BaseModel):
    submission_id: uuid.UUID
    publication_version: int
    published_pavement: int
    published_traffic: int
    published_chainage: int
    published_boq: int
    published_spatial: int
    already_published_skipped: int
    validation_errors: list[dict]


@router.post("/{submission_id}/publish", response_model=PublishResponse)
def publish_submission(
    submission_id: uuid.UUID,
    publication_version: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> PublishResponse:
    """Publish APPROVED staging records transactionally into production engineering tables."""
    submission = get_submission_for_user(db, submission_id, user)

    res = publish_approved_submission(
        db=db,
        submission=submission,
        publication_version=publication_version,
    )
    return PublishResponse(
        submission_id=res.submission_id,
        publication_version=res.publication_version,
        published_pavement=res.published_pavement,
        published_traffic=res.published_traffic,
        published_chainage=res.published_chainage,
        published_boq=res.published_boq,
        published_spatial=res.published_spatial,
        already_published_skipped=res.already_published_skipped,
        validation_errors=res.validation_errors,
    )
