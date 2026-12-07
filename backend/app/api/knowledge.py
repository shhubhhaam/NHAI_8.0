from dataclasses import asdict
from typing import Any
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthenticatedUser,
    get_current_user,
    get_project_for_user,
    get_submission_for_user,
    require_reviewer,
)
from app.database.session import SessionLocal, get_db
from app.ingestion.embeddings.chunking import compute_content_hash
from app.ingestion.embeddings.indexing import index_submission_embeddings
from app.ingestion.embeddings.model import BgeM3EmbeddingProvider, EmbeddingProvider
from app.models.core import Submission
from app.models.knowledge import ReferenceStandard
from app.services.retrieval import hybrid_search

router = APIRouter(prefix="/api/knowledge", tags=["knowledge & hybrid retrieval"])


def get_embedding_provider() -> EmbeddingProvider:
    return BgeM3EmbeddingProvider()


class IndexEmbeddingsResponse(BaseModel):
    submission_id: uuid.UUID
    status: str
    embedded_count: int = 0
    skipped_unchanged_count: int = 0
    withdrawn_count: int = 0
    excluded_non_semantic_count: int = 0


class ReferenceStandardCreate(BaseModel):
    standard_code: str = Field(..., examples=["IRC:37-2018"])
    edition: str | None = None
    clause_number: str = Field(..., examples=["4.2.1"])
    title: str | None = None
    content: str


class ReferenceStandardRead(BaseModel):
    id: uuid.UUID
    standard_code: str
    edition: str | None
    clause_number: str
    title: str | None
    content: str
    embedding_model: str


class HybridSearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    project_id: uuid.UUID | None = None
    top_k: int = Field(default=5, ge=1, le=20)


class HybridSearchResponse(BaseModel):
    query: str
    semantic_chunks: list[dict[str, Any]]
    reference_standards: list[dict[str, Any]]
    structured_engineering: dict[str, list[dict[str, Any]]]


def _bg_index_embeddings(submission_id: uuid.UUID, provider: EmbeddingProvider) -> None:
    db = SessionLocal()
    try:
        sub = db.get(Submission, submission_id)
        if sub is not None:
            index_submission_embeddings(db=db, submission=sub, provider=provider)
    finally:
        db.close()


@router.post("/submissions/{submission_id}/index-embeddings", response_model=IndexEmbeddingsResponse)
def trigger_embedding_indexing(
    submission_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    background: bool = Query(default=False),
    embedding_version: str = Query(default="v1"),
    db: Session = Depends(get_db),
    provider: EmbeddingProvider = Depends(get_embedding_provider),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> IndexEmbeddingsResponse:
    """Selectively generate pgvector embeddings for APPROVED semantic text blocks."""
    sub = get_submission_for_user(db, submission_id, user)

    if background:
        background_tasks.add_task(_bg_index_embeddings, sub.id, provider)
        return IndexEmbeddingsResponse(submission_id=sub.id, status="QUEUED")

    res = index_submission_embeddings(
        db=db, submission=sub, provider=provider, embedding_version=embedding_version
    )
    return IndexEmbeddingsResponse(
        submission_id=res.submission_id,
        status="COMPLETED",
        embedded_count=res.embedded_count,
        skipped_unchanged_count=res.skipped_unchanged_count,
        withdrawn_count=res.withdrawn_count,
        excluded_non_semantic_count=res.excluded_non_semantic_count,
    )


@router.post("/standards", response_model=ReferenceStandardRead, status_code=201)
def add_reference_standard(
    payload: ReferenceStandardCreate,
    db: Session = Depends(get_db),
    provider: EmbeddingProvider = Depends(get_embedding_provider),
    _user: AuthenticatedUser = Depends(require_reviewer),
) -> ReferenceStandardRead:
    """Register an IRC/MoRTH/NHAI reference standard clause and generate its embedding."""
    canonical = (
        f"Standard: {payload.standard_code} ({payload.edition or 'Current'})\n"
        f"Clause: {payload.clause_number} - {payload.title or ''}\n\n{payload.content}"
    )
    c_hash = compute_content_hash(canonical)
    existing = db.scalar(
        select(ReferenceStandard).where(ReferenceStandard.content_hash == c_hash).limit(1)
    )
    if existing is not None:
        return ReferenceStandardRead(
            id=existing.id,
            standard_code=existing.standard_code,
            edition=existing.edition,
            clause_number=existing.clause_number,
            title=existing.title,
            content=existing.content,
            embedding_model=existing.embedding_model,
        )

    vec = provider.embed_texts([canonical])[0]
    std = ReferenceStandard(
        standard_code=payload.standard_code,
        edition=payload.edition,
        clause_number=payload.clause_number,
        title=payload.title,
        content=payload.content,
        embedding=vec,
        embedding_model=provider.model_name,
        content_hash=c_hash,
    )
    db.add(std)
    db.commit()
    db.refresh(std)
    return ReferenceStandardRead(
        id=std.id,
        standard_code=std.standard_code,
        edition=std.edition,
        clause_number=std.clause_number,
        title=std.title,
        content=std.content,
        embedding_model=std.embedding_model,
    )


@router.post("/search", response_model=HybridSearchResponse)
def search_knowledge_and_engineering(
    payload: HybridSearchRequest,
    db: Session = Depends(get_db),
    provider: EmbeddingProvider = Depends(get_embedding_provider),
    user: AuthenticatedUser = Depends(get_current_user),
) -> HybridSearchResponse:
    """Hybrid retrieval combining pgvector semantic search with exact SQL engineering tables."""
    if user.role != "admin":
        if payload.project_id is None:
            raise HTTPException(
                status_code=422,
                detail="Reviewers must select one of their projects before searching.",
            )
        get_project_for_user(db, payload.project_id, user)

    res = hybrid_search(
        db=db,
        query=payload.query,
        project_id=payload.project_id,
        top_k=payload.top_k,
        provider=provider,
    )
    return HybridSearchResponse(
        query=res.query,
        semantic_chunks=[asdict(h) for h in res.semantic_chunks],
        reference_standards=[asdict(h) for h in res.reference_standards],
        structured_engineering=res.structured_engineering,
    )
