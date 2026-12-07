from dataclasses import dataclass, field
import math
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingestion.embeddings.model import BgeM3EmbeddingProvider, EmbeddingProvider
from app.models.engineering import (
    BoqItem,
    ChainageSection,
    PavementRecord,
    TrafficRecord,
)
from app.models.knowledge import ApprovedDocumentChunk, ReferenceStandard


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


@dataclass
class SemanticHit:
    source_type: str  # DOCUMENT_CHUNK | REFERENCE_STANDARD
    record_id: uuid.UUID
    score: float
    title: str | None
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class HybridSearchResult:
    query: str
    semantic_chunks: list[SemanticHit]
    reference_standards: list[SemanticHit]
    structured_engineering: dict[str, list[dict[str, Any]]]


def hybrid_search(
    db: Session,
    query: str,
    project_id: uuid.UUID | None = None,
    top_k: int = 5,
    provider: EmbeddingProvider | None = None,
) -> HybridSearchResult:
    """Combine exact SQL engineering queries with pgvector semantic retrieval."""
    embedder = provider or BgeM3EmbeddingProvider()
    query_vec = embedder.embed_texts([query])[0]
    is_pg = bool(db.bind and db.bind.dialect.name == "postgresql")

    # 1. Semantic search over APPROVED & COMPLETED document chunks
    chunk_stmt = select(ApprovedDocumentChunk).where(
        ApprovedDocumentChunk.approval_status == "APPROVED",
        ApprovedDocumentChunk.embedding_status == "COMPLETED",
        ApprovedDocumentChunk.embedding.is_not(None),
    )
    if project_id is not None:
        chunk_stmt = chunk_stmt.where(ApprovedDocumentChunk.project_id == project_id)

    chunk_hits: list[SemanticHit] = []
    if is_pg:
        dist_expr = ApprovedDocumentChunk.embedding.cosine_distance(query_vec)
        rows = db.execute(
            select(ApprovedDocumentChunk, dist_expr.label("dist"))
            .where(
                ApprovedDocumentChunk.approval_status == "APPROVED",
                ApprovedDocumentChunk.embedding_status == "COMPLETED",
                ApprovedDocumentChunk.embedding.is_not(None),
                *(
                    [ApprovedDocumentChunk.project_id == project_id]
                    if project_id is not None
                    else []
                ),
            )
            .order_by(dist_expr.asc())
            .limit(top_k)
        ).all()
        for ch, dist in rows:
            chunk_hits.append(
                SemanticHit(
                    source_type="DOCUMENT_CHUNK",
                    record_id=ch.chunk_id,
                    score=round(1.0 - float(dist), 4),
                    title=ch.section_name,
                    content=ch.content,
                    metadata={"document_id": str(ch.document_id), "page_start": ch.page_start},
                )
            )
    else:
        chunks = list(db.scalars(chunk_stmt))
        scored = [
            (ch, _cosine_similarity(query_vec, ch.embedding or []))
            for ch in chunks
        ]
        scored.sort(key=lambda pair: pair[1], reverse=True)
        for ch, score in scored[:top_k]:
            chunk_hits.append(
                SemanticHit(
                    source_type="DOCUMENT_CHUNK",
                    record_id=ch.chunk_id,
                    score=round(score, 4),
                    title=ch.section_name,
                    content=ch.content,
                    metadata={"document_id": str(ch.document_id), "page_start": ch.page_start},
                )
            )

    # 2. Semantic search over reference standards
    std_hits: list[SemanticHit] = []
    if is_pg:
        dist_expr = ReferenceStandard.embedding.cosine_distance(query_vec)
        rows = db.execute(
            select(ReferenceStandard, dist_expr.label("dist"))
            .where(ReferenceStandard.embedding.is_not(None))
            .order_by(dist_expr.asc())
            .limit(top_k)
        ).all()
        for st, dist in rows:
            std_hits.append(
                SemanticHit(
                    source_type="REFERENCE_STANDARD",
                    record_id=st.id,
                    score=round(1.0 - float(dist), 4),
                    title=f"{st.standard_code} Cl. {st.clause_number}",
                    content=st.content,
                    metadata={"standard_code": st.standard_code, "edition": st.edition},
                )
            )
    else:
        stds = list(db.scalars(select(ReferenceStandard).where(ReferenceStandard.embedding.is_not(None))))
        scored_std = [(st, _cosine_similarity(query_vec, st.embedding or [])) for st in stds]
        scored_std.sort(key=lambda pair: pair[1], reverse=True)
        for st, score in scored_std[:top_k]:
            std_hits.append(
                SemanticHit(
                    source_type="REFERENCE_STANDARD",
                    record_id=st.id,
                    score=round(score, 4),
                    title=f"{st.standard_code} Cl. {st.clause_number}",
                    content=st.content,
                    metadata={"standard_code": st.standard_code, "edition": st.edition},
                )
            )

    # 3. Exact SQL queries over structured engineering records
    structured: dict[str, list[dict[str, Any]]] = {
        "pavement_records": [],
        "traffic_records": [],
        "chainage_sections": [],
        "boq_items": [],
    }
    if project_id is not None:
        for p in db.scalars(
            select(PavementRecord).where(PavementRecord.project_id == project_id).limit(20)
        ):
            structured["pavement_records"].append(
                {
                    "layer_name": p.layer_name,
                    "value": p.value,
                    "unit": p.unit,
                    "original_value": p.original_value,
                    "source_page": p.source_page,
                }
            )
        for t in db.scalars(
            select(TrafficRecord).where(TrafficRecord.project_id == project_id).limit(20)
        ):
            structured["traffic_records"].append(
                {
                    "vehicle_category": t.vehicle_category,
                    "traffic_volume": t.traffic_volume,
                    "unit": t.unit,
                }
            )
        for c in db.scalars(
            select(ChainageSection).where(ChainageSection.project_id == project_id).limit(20)
        ):
            structured["chainage_sections"].append(
                {
                    "start_chainage_original": c.start_chainage_original,
                    "start_chainage_m": c.start_chainage_m,
                    "end_chainage_original": c.end_chainage_original,
                    "end_chainage_m": c.end_chainage_m,
                    "alignment_reference": c.alignment_reference,
                }
            )
        for b in db.scalars(select(BoqItem).where(BoqItem.project_id == project_id).limit(20)):
            structured["boq_items"].append(
                {"description": b.description, "quantity": b.quantity, "unit": b.unit}
            )

    return HybridSearchResult(
        query=query,
        semantic_chunks=chunk_hits,
        reference_standards=std_hits,
        structured_engineering=structured,
    )
