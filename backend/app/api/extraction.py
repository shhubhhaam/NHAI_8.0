import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import SessionLocal, get_db
from app.ingestion.orchestrator import run_extraction_for_document
from app.models.core import Document
from app.models.staging import (
    ExtractedFact,
    ExtractedTable,
    ExtractedTextBlock,
    ExtractionJob,
    ExtractionWarning,
)
from app.schemas.staging import (
    ExtractedFactRead,
    ExtractedTableRead,
    ExtractedTextBlockRead,
    ExtractionJobRead,
    ExtractionResultsRead,
    ExtractionWarningRead,
)
from app.storage.base import StorageBackend
from app.storage.local import get_storage_backend

router = APIRouter(prefix="/api/extraction", tags=["extraction"])


def _run_background_extraction(document_id: uuid.UUID, storage: StorageBackend) -> None:
    db = SessionLocal()
    try:
        doc = db.get(Document, document_id)
        if doc is not None:
            run_extraction_for_document(db=db, storage=storage, document=doc)
    finally:
        db.close()


@router.post("/{document_id}/start", response_model=ExtractionJobRead, status_code=status.HTTP_202_ACCEPTED)
def start_extraction(
    document_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    background: bool = Query(default=False, description="Run extraction asynchronously in background"),
    db: Session = Depends(get_db),
    storage: StorageBackend = Depends(get_storage_backend),
) -> ExtractionJob:
    """Start Stage 1 extraction for a registered document."""
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")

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
        background_tasks.add_task(_run_background_extraction, doc.id, storage)
        return job

    return run_extraction_for_document(db=db, storage=storage, document=doc)


@router.get("/{document_id}/results", response_model=ExtractionResultsRead)
def get_extraction_results(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> ExtractionResultsRead:
    """Retrieve the latest Stage 1 extraction job and its staging records for a document."""
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")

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
        warnings=[ExtractionWarningRead.model_validate(w) for w in warnings],
    )
