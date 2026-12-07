from datetime import datetime, timezone
import logging
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthenticatedUser,
    get_current_user,
    get_document_for_user,
    get_submission_for_user,
    require_reviewer,
)
from app.database.session import SessionLocal, get_db
from app.ingestion.orchestrator import run_extraction_for_document
from app.models.core import Document, Submission
from app.models.staging import (
    ExtractedFact,
    ExtractedGeometry,
    ExtractedTable,
    ExtractedTextBlock,
    ExtractionJob,
    ExtractionWarning,
)
from app.schemas.staging import (
    ExtractedFactRead,
    ExtractedGeometryRead,
    ExtractedTableRead,
    ExtractedTextBlockRead,
    ExtractionJobRead,
    ExtractionResultsRead,
    ExtractionWarningRead,
    ExtractionBatchJobRead,
    ExtractionBatchRead,
)
from app.storage.base import StorageBackend
from app.storage.local import get_storage_backend

router = APIRouter(prefix="/api/extraction", tags=["extraction"])
logger = logging.getLogger(__name__)


def _run_extraction_job(
    document_id: uuid.UUID,
    job_id: uuid.UUID,
    storage: StorageBackend,
) -> None:
    db = SessionLocal()
    try:
        job = db.get(ExtractionJob, job_id)
        doc = db.get(Document, document_id)
        if job is None or doc is None:
            logger.error(
                "Could not run extraction job %s for missing document %s",
                job_id,
                document_id,
            )
            return
        run_extraction_for_document(db=db, storage=storage, document=doc, job=job)
    except Exception as exc:
        db.rollback()
        logger.exception("Extraction job %s failed for document %s", job_id, document_id)
        job = db.get(ExtractionJob, job_id)
        doc = db.get(Document, document_id)
        if job is not None:
            job.status = "FAILED"
            job.error_message = str(exc)[:4000]
            job.completed_at = datetime.now(timezone.utc)
        if doc is not None:
            doc.status = "EXTRACTION_FAILED"
        try:
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("Could not persist failure state for extraction job %s", job_id)
    finally:
        db.close()


def _run_extraction_batch(
    batch_id: uuid.UUID,
    jobs: list[tuple[uuid.UUID, uuid.UUID]],
    storage: StorageBackend,
) -> None:
    for document_id, job_id in jobs:
        _run_extraction_job(document_id, job_id, storage)


def _batch_status(
    db: Session,
    batch_id: uuid.UUID,
    submission_id: uuid.UUID,
) -> ExtractionBatchRead:
    rows = db.execute(
        select(ExtractionJob, Document)
        .join(Document, Document.id == ExtractionJob.document_id)
        .where(
            ExtractionJob.batch_id == batch_id,
            ExtractionJob.submission_id == submission_id,
        )
        .order_by(ExtractionJob.created_at, ExtractionJob.id)
    ).all()
    if not rows:
        raise HTTPException(status_code=404, detail="Extraction batch not found")

    jobs = [
        ExtractionBatchJobRead(
            id=job.id,
            document_id=document.id,
            document_code=document.document_code,
            filename=document.filename,
            status=job.status,
            error_message=job.error_message,
            started_at=job.started_at,
            completed_at=job.completed_at,
        )
        for job, document in rows
    ]
    statuses = [job.status for job in jobs]
    return ExtractionBatchRead(
        batch_id=batch_id,
        submission_id=submission_id,
        total_jobs=len(jobs),
        completed_jobs=statuses.count("COMPLETED"),
        failed_jobs=statuses.count("FAILED"),
        pending_jobs=statuses.count("PENDING"),
        running_jobs=statuses.count("RUNNING"),
        jobs=jobs,
    )


@router.post(
    "/submissions/{submission_id}/start",
    response_model=ExtractionBatchRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_submission_extraction(
    submission_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    storage: StorageBackend = Depends(get_storage_backend),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> ExtractionBatchRead:
    """Queue extraction jobs for every registered document in a submission."""
    submission = get_submission_for_user(db, submission_id, user)
    submission = db.scalar(
        select(Submission)
        .where(Submission.id == submission.id)
        .with_for_update()
    )

    documents = list(
        db.scalars(
            select(Document)
            .where(Document.submission_id == submission_id)
            .order_by(Document.document_code, Document.id)
        )
    )
    if not documents:
        raise HTTPException(status_code=409, detail="This submission has no documents to extract")

    active_job_exists = db.scalar(
        select(ExtractionJob.id)
        .where(
            ExtractionJob.submission_id == submission_id,
            ExtractionJob.status.in_(["PENDING", "RUNNING"]),
        )
        .limit(1)
    )
    if active_job_exists is not None:
        raise HTTPException(
            status_code=409,
            detail="An extraction is already queued or running for this submission.",
        )

    batch_id = uuid.uuid4()
    jobs: list[tuple[uuid.UUID, uuid.UUID]] = []
    for document in documents:
        job_id = uuid.uuid4()
        db.add(
            ExtractionJob(
                id=job_id,
                document_id=document.id,
                submission_id=submission_id,
                batch_id=batch_id,
                status="PENDING",
                extractor_version="phase3-v1",
            )
        )
        document.status = "EXTRACTION_QUEUED"
        jobs.append((document.id, job_id))
    db.commit()

    background_tasks.add_task(_run_extraction_batch, batch_id, jobs, storage)
    return _batch_status(db, batch_id, submission_id)


@router.get(
    "/submissions/{submission_id}/batches/{batch_id}",
    response_model=ExtractionBatchRead,
)
def get_submission_extraction_batch(
    submission_id: uuid.UUID,
    batch_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(get_current_user),
) -> ExtractionBatchRead:
    """Return progress and per-document results for a submission extraction batch."""
    get_submission_for_user(db, submission_id, user)
    return _batch_status(db, batch_id, submission_id)


@router.post("/{document_id}/start", response_model=ExtractionJobRead, status_code=status.HTTP_202_ACCEPTED)
def start_extraction(
    document_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    background: bool = Query(default=False, description="Run extraction asynchronously in background"),
    db: Session = Depends(get_db),
    storage: StorageBackend = Depends(get_storage_backend),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> ExtractionJob:
    """Start Stage 1 extraction for a registered document."""
    doc = get_document_for_user(db, document_id, user)

    if background:
        job = ExtractionJob(
            document_id=doc.id,
            submission_id=doc.submission_id,
            status="PENDING",
            extractor_version="phase3-v1",
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        background_tasks.add_task(_run_extraction_job, doc.id, job.id, storage)
        return job

    return run_extraction_for_document(db=db, storage=storage, document=doc)


@router.get("/{document_id}/results", response_model=ExtractionResultsRead)
def get_extraction_results(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(get_current_user),
) -> ExtractionResultsRead:
    """Retrieve the latest Stage 1 extraction job and its staging records for a document."""
    doc = get_document_for_user(db, document_id, user)

    job = db.scalar(
        select(ExtractionJob)
        .where(ExtractionJob.document_id == document_id)
        .order_by(ExtractionJob.created_at.desc())
        .limit(1)
    )
    if job is None:
        raise HTTPException(status_code=404, detail="No extraction job found for this document")

    text_blocks = list(
        db.scalars(
            select(ExtractedTextBlock)
            .where(ExtractedTextBlock.extraction_job_id == job.id)
            .order_by(ExtractedTextBlock.page_number.asc(), ExtractedTextBlock.block_index.asc())
        )
    )
    tables = list(
        db.scalars(
            select(ExtractedTable)
            .where(ExtractedTable.extraction_job_id == job.id)
            .order_by(ExtractedTable.table_number.asc())
        )
    )
    facts = list(
        db.scalars(
            select(ExtractedFact).where(ExtractedFact.extraction_job_id == job.id)
        )
    )
    geometries = list(
        db.scalars(
            select(ExtractedGeometry).where(ExtractedGeometry.extraction_job_id == job.id)
        )
    )
    warnings = list(
        db.scalars(
            select(ExtractionWarning).where(ExtractionWarning.extraction_job_id == job.id)
        )
    )

    return ExtractionResultsRead(
        job=ExtractionJobRead.model_validate(job),
        text_blocks=[ExtractedTextBlockRead.model_validate(b) for b in text_blocks],
        tables=[ExtractedTableRead.model_validate(t) for t in tables],
        facts=[ExtractedFactRead.model_validate(f) for f in facts],
        geometries=[ExtractedGeometryRead.model_validate(g) for g in geometries],
        warnings=[ExtractionWarningRead.model_validate(w) for w in warnings],
    )
