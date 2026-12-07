from dataclasses import dataclass
import hashlib
import uuid

from app.models.core import Document, Project
from app.models.staging import ExtractedTextBlock

# Only semantic prose / schedule / technical report documents are eligible for vector embedding.
# Raw numerical BOQ, Curve Reports, and GIS Alignment coordinates are queried via SQL/PostGIS.
ELIGIBLE_SEMANTIC_DOC_TYPES: set[str] = {
    "MAIN_DPR",
    "PAVEMENT_REPORT",
    "TRAFFIC_REPORT",
    "SCHEDULE_A",
    "SCHEDULE_B",
    "SCHEDULE_C",
    "SCHEDULE_D",
    "PATSC_PRESENTATION",
    "GEOTECH_INVESTIGATION",
    "HYDROLOGY_DRAINAGE",
    "ROAD_SAFETY_AUDIT",
    "ENVIRONMENT_FOREST",
}


@dataclass(frozen=True)
class CandidateChunk:
    project_id: uuid.UUID
    document_id: uuid.UUID
    submission_id: uuid.UUID
    source_block_id: uuid.UUID
    section_name: str | None
    page_start: int
    page_end: int
    content: str
    content_hash: str


def compute_content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def build_contextual_chunk(
    project: Project,
    document: Document,
    block: ExtractedTextBlock,
) -> CandidateChunk | None:
    """Build a canonical contextual text chunk from an APPROVED/PUBLISHED text block."""
    if document.document_type not in ELIGIBLE_SEMANTIC_DOC_TYPES:
        return None
    if block.review_status not in {"APPROVED", "PUBLISHED"}:
        return None

    corr = block.corrected_payload or {}
    effective_text = str(corr.get("text", block.text)).strip()
    if not effective_text:
        return None

    section = block.section_heading or document.document_type
    canonical = (
        f"Project: {project.project_code} ({project.name})\n"
        f"Document: {document.filename} [{document.document_type}]\n"
        f"Section: {section}\n"
        f"Page: {block.page_number}\n\n"
        f"Content:\n{effective_text}"
    )
    return CandidateChunk(
        project_id=project.id,
        document_id=document.id,
        submission_id=document.submission_id,
        source_block_id=block.id,
        section_name=section,
        page_start=block.page_number,
        page_end=block.page_number,
        content=canonical,
        content_hash=compute_content_hash(canonical),
    )
