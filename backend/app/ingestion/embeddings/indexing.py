from dataclasses import dataclass
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingestion.embeddings.chunking import CandidateChunk, build_contextual_chunk
from app.ingestion.embeddings.model import BgeM3EmbeddingProvider, EmbeddingProvider
from app.models.core import Document, Project, Submission
from app.models.knowledge import ApprovedDocumentChunk
from app.models.staging import ExtractedTextBlock


@dataclass
class EmbeddingIndexResult:
    submission_id: uuid.UUID
    embedded_count: int = 0
    skipped_unchanged_count: int = 0
    withdrawn_count: int = 0
    excluded_non_semantic_count: int = 0


def index_submission_embeddings(
    db: Session,
    submission: Submission,
    provider: EmbeddingProvider | None = None,
    embedding_version: str = "v1",
    batch_size: int = 16,
) -> EmbeddingIndexResult:
    """Selectively chunk and embed APPROVED semantic text blocks, avoiding duplicates
    and withdrawing vectors for blocks that were corrected or rejected.
    """
    embedder = provider or BgeM3EmbeddingProvider()
    res = EmbeddingIndexResult(submission_id=submission.id)

    project = db.get(Project, submission.project_id)
    if project is None:
        return res

    docs = list(db.scalars(select(Document).where(Document.submission_id == submission.id)))
    doc_map = {d.id: d for d in docs}
    if not doc_map:
        return res

    all_blocks = list(
        db.scalars(
            select(ExtractedTextBlock).where(
                ExtractedTextBlock.document_id.in_(doc_map.keys())
            )
        )
    )

    candidates: dict[uuid.UUID, CandidateChunk] = {}
    for blk in all_blocks:
        if blk.review_status not in {"APPROVED", "PUBLISHED"}:
            continue
        doc = doc_map[blk.document_id]
        chunk = build_contextual_chunk(project, doc, blk)
        if chunk is None:
            res.excluded_non_semantic_count += 1
            continue
        candidates[blk.id] = chunk

    existing_chunks = list(
        db.scalars(
            select(ApprovedDocumentChunk).where(
                ApprovedDocumentChunk.submission_id == submission.id,
                ApprovedDocumentChunk.approval_status == "APPROVED",
            )
        )
    )

    active_hashes: set[tuple[uuid.UUID, str]] = set()
    for ch in existing_chunks:
        cand = candidates.get(ch.source_block_id) if ch.source_block_id else None
        is_unchanged = (
            cand is not None
            and ch.content_hash == cand.content_hash
            and ch.embedding_model == embedder.model_name
            and ch.embedding_version == embedding_version
            and ch.embedding_status == "COMPLETED"
        )
        if is_unchanged:
            active_hashes.add((ch.source_block_id, ch.content_hash))
            res.skipped_unchanged_count += 1
        else:
            # Withdraw outdated or rejected/corrected chunk so it never appears in retrieval
            ch.approval_status = "WITHDRAWN"
            ch.embedding_status = "WITHDRAWN"
            res.withdrawn_count += 1

    to_embed = [
        cand
        for blk_id, cand in candidates.items()
        if (blk_id, cand.content_hash) not in active_hashes
    ]

    for start in range(0, len(to_embed), batch_size):
        batch = to_embed[start : start + batch_size]
        vectors = embedder.embed_texts([c.content for c in batch])
        for cand, vec in zip(batch, vectors):
            db.add(
                ApprovedDocumentChunk(
                    project_id=cand.project_id,
                    document_id=cand.document_id,
                    submission_id=cand.submission_id,
                    source_block_id=cand.source_block_id,
                    section_name=cand.section_name,
                    page_start=cand.page_start,
                    page_end=cand.page_end,
                    content=cand.content,
                    embedding=vec,
                    embedding_model=embedder.model_name,
                    embedding_version=embedding_version,
                    embedding_status="COMPLETED",
                    content_hash=cand.content_hash,
                    approval_status="APPROVED",
                )
            )
            res.embedded_count += 1

    db.commit()
    return res
