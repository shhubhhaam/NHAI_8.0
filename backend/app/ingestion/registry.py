from datetime import datetime, timezone
import hashlib
import logging
import mimetypes
from pathlib import Path
import re
import uuid
from typing import BinaryIO

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ingestion.classifier import classify_document
from app.models.core import Document, Project, Submission
from app.storage.base import StorageBackend

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
logger = logging.getLogger(__name__)


def measure_content(content: bytes | bytearray | BinaryIO) -> tuple[str, int]:
    """Hash content and count its bytes without buffering a file stream in memory."""
    if isinstance(content, (bytes, bytearray)):
        return hashlib.sha256(content).hexdigest(), len(content)

    start = content.tell()
    digest = hashlib.sha256()
    size = 0
    try:
        while True:
            chunk = content.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
    finally:
        content.seek(start)
    return digest.hexdigest(), size


def sanitize_filename(filename: str) -> str:
    """Return a filesystem-safe filename while keeping the original name in DB metadata."""
    base = Path(filename).name
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip("._")
    return cleaned or "document.bin"


def next_document_code(db: Session, submission_id: uuid.UUID) -> str:
    """Generate sequential DOC_001, DOC_002, ... per submission."""
    count = db.scalar(
        select(func.count(Document.id)).where(Document.submission_id == submission_id)
    )
    return f"DOC_{(count or 0) + 1:03d}"


def register_document(
    db: Session,
    storage: StorageBackend,
    project: Project,
    submission: Submission,
    filename: str,
    content: bytes | bytearray | BinaryIO,
    content_type: str | None = None,
    content_preview: str | None = None,
) -> Document:
    """Register a DPR document, detect duplicates via SHA-256, classify it, and store unmodified bytes."""
    file_hash, file_size = measure_content(content)
    ext = Path(filename).suffix.lower().lstrip(".") or "bin"
    guessed_mime, _ = mimetypes.guess_type(filename)
    mime_type = content_type or guessed_mime or "application/octet-stream"

    # Check for duplicate content within the same project
    existing_doc = db.scalar(
        select(Document)
        .where(
            Document.project_id == project.id,
            Document.file_hash == file_hash,
            Document.is_duplicate.is_(False),
        )
        .order_by(Document.created_at.asc())
        .limit(1)
    )
    is_duplicate = existing_doc is not None
    duplicate_of_id = existing_doc.id if existing_doc else None

    doc_id = uuid.uuid4()
    doc_code = next_document_code(db, submission.id)
    safe_name = sanitize_filename(filename)
    storage_key = (
        f"{project.project_code}/{submission.submission_code}_{submission.submission_revision}"
        f"/{doc_id}_{safe_name}"
    )

    # Store original file without modifying its bytes
    stored_path = storage.save(storage_key, content)

    try:
        classification = classify_document(
            filename=filename,
            extension=ext,
            content_preview=content_preview,
        )

        doc = Document(
            id=doc_id,
            project_id=project.id,
            submission_id=submission.id,
            document_code=doc_code,
            filename=Path(filename).name,
            document_type=classification.document_type.value,
            classification_confidence=classification.confidence,
            classification_method=classification.method,
            file_hash=file_hash,
            file_size=file_size,
            extension=ext,
            mime_type=mime_type,
            storage_path=stored_path,
            is_duplicate=is_duplicate,
            duplicate_of_document_id=duplicate_of_id,
            status="DUPLICATE_DETECTED" if is_duplicate else "REGISTERED",
            uploaded_at=datetime.now(timezone.utc),
        )
        db.add(doc)
        db.flush()
        return doc
    except Exception:
        try:
            storage.delete(stored_path)
        except OSError:
            logger.exception("Could not remove a partially registered document at %s", stored_path)
        raise
