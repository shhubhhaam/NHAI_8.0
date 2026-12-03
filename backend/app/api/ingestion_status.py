from collections import Counter
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.core import Document, Submission
from app.schemas.core import DocumentType, SubmissionStatusRead

router = APIRouter(prefix="/api/submissions", tags=["ingestion status"])


@router.get("/{submission_id}/status", response_model=SubmissionStatusRead)
def get_submission_status(
    submission_id: uuid.UUID, db: Session = Depends(get_db)
) -> SubmissionStatusRead:
    """Return ingestion & document classification summary for a submission."""
    submission = db.get(Submission, submission_id)
    if submission is None:
        raise HTTPException(status_code=404, detail="Submission not found")

    docs = list(db.scalars(select(Document).where(Document.submission_id == submission_id)))
    by_type = Counter(d.document_type for d in docs)
    by_status = Counter(d.status for d in docs)

    return SubmissionStatusRead(
        submission_id=submission.id,
        project_id=submission.project_id,
        submission_code=submission.submission_code,
        submission_revision=submission.submission_revision,
        status=submission.status,
        total_documents=len(docs),
        duplicate_documents=sum(1 for d in docs if d.is_duplicate),
        unclassified_documents=sum(
            1 for d in docs if d.document_type == DocumentType.UNCLASSIFIED.value
        ),
        documents_by_type=dict(by_type),
        documents_by_status=dict(by_status),
    )
