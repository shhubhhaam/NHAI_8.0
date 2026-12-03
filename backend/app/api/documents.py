import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.ingestion.registry import register_document
from app.models.core import Document, Project, Submission
from app.schemas.core import (
    DocumentClassificationUpdate,
    DocumentRead,
    DocumentUploadResult,
)
from app.storage.base import StorageBackend
from app.storage.local import get_storage_backend

router = APIRouter(prefix="/api/documents", tags=["documents"])


@router.post("/upload", response_model=DocumentUploadResult, status_code=status.HTTP_201_CREATED)
async def upload_documents(
    submission_id: uuid.UUID = Form(...),
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    storage: StorageBackend = Depends(get_storage_backend),
) -> DocumentUploadResult:
    """Upload one or more DPR files into a submission, compute SHA-256, detect duplicates, and classify."""
    submission = db.get(Submission, submission_id)
    if submission is None:
        raise HTTPException(status_code=404, detail="Submission not found")

    project = db.get(Project, submission.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Parent project not found")

    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    registered: list[Document] = []
    duplicates_count = 0

    for upload in files:
        raw_bytes = await upload.read()
        doc = register_document(
            db=db,
            storage=storage,
            project=project,
            submission=submission,
            filename=upload.filename or "unnamed.bin",
            content=raw_bytes,
            content_type=upload.content_type,
        )
        if doc.is_duplicate:
            duplicates_count += 1
        registered.append(doc)

    db.commit()
    for doc in registered:
        db.refresh(doc)

    return DocumentUploadResult(
        submission_id=submission.id,
        total_uploaded=len(registered),
        duplicates_detected=duplicates_count,
        documents=[DocumentRead.model_validate(d) for d in registered],
    )


@router.get("/{document_id}", response_model=DocumentRead)
def get_document(document_id: uuid.UUID, db: Session = Depends(get_db)) -> Document:
    """Retrieve metadata for a registered document."""
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return doc


@router.get("/submission/{submission_id}", response_model=list[DocumentRead])
def list_submission_documents(
    submission_id: uuid.UUID, db: Session = Depends(get_db)
) -> list[Document]:
    """List all registered documents in a submission."""
    submission = db.get(Submission, submission_id)
    if submission is None:
        raise HTTPException(status_code=404, detail="Submission not found")
    return list(
        db.scalars(
            select(Document)
            .where(Document.submission_id == submission_id)
            .order_by(Document.document_code.asc())
        )
    )


@router.patch("/{document_id}/classification", response_model=DocumentRead)
def override_document_classification(
    document_id: uuid.UUID,
    payload: DocumentClassificationUpdate,
    db: Session = Depends(get_db),
) -> Document:
    """Manually correct a document's classification."""
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")

    doc.document_type = payload.document_type.value
    doc.classification_confidence = payload.confidence
    doc.classification_method = "MANUAL"
    db.commit()
    db.refresh(doc)
    return doc
