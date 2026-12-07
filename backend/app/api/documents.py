import logging
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
import pymupdf
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthenticatedUser,
    get_current_user,
    get_document_for_user,
    get_submission_for_user,
    require_reviewer,
)
from app.database.session import get_db
from app.ingestion.registry import register_document
from app.models.core import Document, DocumentCategory, Project, Submission
from app.schemas.core import (
    DocumentClassificationUpdate,
    DocumentCategoryRead,
    DocumentDeleteResult,
    DocumentRead,
    DocumentUploadResult,
)
from app.storage.base import StorageBackend
from app.storage.local import get_storage_backend

router = APIRouter(prefix="/api/documents", tags=["documents"])
logger = logging.getLogger(__name__)


@router.post("/upload", response_model=DocumentUploadResult, status_code=status.HTTP_201_CREATED)
async def upload_documents(
    submission_id: uuid.UUID = Form(...),
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    storage: StorageBackend = Depends(get_storage_backend),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> DocumentUploadResult:
    """Upload one or more DPR files into a submission, compute SHA-256, detect duplicates, and classify."""
    submission = get_submission_for_user(db, submission_id, user)
    project = db.get(Project, submission.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Parent project not found")

    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    registered: list[Document] = []
    duplicates_count = 0

    try:
        for upload in files:
            await upload.seek(0)
            doc = register_document(
                db=db,
                storage=storage,
                project=project,
                submission=submission,
                filename=upload.filename or "unnamed.bin",
                content=upload.file,
                content_type=upload.content_type,
            )
            if doc.is_duplicate:
                duplicates_count += 1
            registered.append(doc)

        db.commit()
    except Exception:
        db.rollback()
        for doc in registered:
            try:
                storage.delete(doc.storage_path)
            except OSError:
                logger.exception(
                    "Upload rollback could not remove stored file %s",
                    doc.storage_path,
                )
        raise

    for doc in registered:
        db.refresh(doc)

    return DocumentUploadResult(
        submission_id=submission.id,
        total_uploaded=len(registered),
        duplicates_detected=duplicates_count,
        documents=[DocumentRead.model_validate(d) for d in registered],
    )


@router.get("/categories", response_model=list[DocumentCategoryRead])
def list_document_categories(
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(get_current_user),
) -> list[DocumentCategory]:
    """Return active document categories from the database catalog."""
    return list(
        db.scalars(
            select(DocumentCategory)
            .where(DocumentCategory.is_active.is_(True))
            .order_by(DocumentCategory.sort_order, DocumentCategory.label)
        )
    )


@router.get("/{document_id}", response_model=DocumentRead)
def get_document(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(get_current_user),
) -> Document:
    """Retrieve metadata for a registered document."""
    return get_document_for_user(db, document_id, user)


@router.get("/submission/{submission_id}", response_model=list[DocumentRead])
def list_submission_documents(
    submission_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(get_current_user),
) -> list[Document]:
    """List all registered documents in a submission."""
    get_submission_for_user(db, submission_id, user)
    return list(
        db.scalars(
            select(Document)
            .where(Document.submission_id == submission_id)
            .order_by(Document.document_code.asc())
        )
    )


@router.delete("/{document_id}", response_model=DocumentDeleteResult)
def delete_document(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    storage: StorageBackend = Depends(get_storage_backend),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> DocumentDeleteResult:
    """Delete a document record and its stored file."""
    doc = get_document_for_user(db, document_id, user)

    filename = doc.filename
    storage_path = doc.storage_path
    db.delete(doc)
    db.commit()

    cleanup_pending = False
    try:
        if storage.exists(storage_path):
            storage.delete(storage_path)
    except OSError:
        cleanup_pending = True
        logger.exception(
            "Document %s was deleted, but its stored file could not be removed",
            document_id,
        )

    return DocumentDeleteResult(
        document_id=document_id,
        filename=filename,
        cleanup_pending=cleanup_pending,
    )


@router.patch("/{document_id}/classification", response_model=DocumentRead)
def override_document_classification(
    document_id: uuid.UUID,
    payload: DocumentClassificationUpdate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> Document:
    """Manually correct a document's classification."""
    doc = get_document_for_user(db, document_id, user)

    category = db.get(DocumentCategory, payload.document_type)
    if category is None or not category.is_active:
        raise HTTPException(status_code=422, detail="Choose an active document category")

    doc.document_type = payload.document_type
    doc.classification_confidence = payload.confidence
    doc.classification_method = "MANUAL"
    db.commit()
    db.refresh(doc)
    return doc


@router.get("/{document_id}/pages/{page_number}/image")
def get_document_page_image(
    document_id: uuid.UUID,
    page_number: int,
    highlight: str | None = Query(
        default=None,
        description="Optional bounding box 'x0,y0,x1,y1' in PDF coordinates to highlight",
    ),
    dpi: int = Query(default=150, ge=72, le=300),
    db: Session = Depends(get_db),
    storage: StorageBackend = Depends(get_storage_backend),
    user: AuthenticatedUser = Depends(get_current_user),
) -> Response:
    """Render an original PDF page as PNG (with optional highlighted source region) for review UI."""
    doc = get_document_for_user(db, document_id, user)
    if doc.extension.lower().lstrip(".") != "pdf":
        raise HTTPException(status_code=400, detail="Page image preview is only supported for PDF files")

    raw_bytes = storage.read(doc.storage_path)
    pdf = pymupdf.open(stream=raw_bytes, filetype="pdf")
    try:
        if page_number < 1 or page_number > len(pdf):
            raise HTTPException(status_code=404, detail=f"Page {page_number} out of range (1..{len(pdf)})")

        page = pdf[page_number - 1]
        if highlight:
            try:
                coords = [float(v) for v in highlight.split(",")]
                if len(coords) == 4:
                    rect = pymupdf.Rect(*coords)
                    page.draw_rect(rect, color=(0.95, 0.25, 0.15), width=2.0, fill=(1.0, 0.85, 0.2), fill_opacity=0.22)
            except ValueError:
                pass

        pix = page.get_pixmap(dpi=dpi)
        png_bytes = pix.tobytes("png")
    finally:
        pdf.close()

    return Response(content=png_bytes, media_type="image/png")
