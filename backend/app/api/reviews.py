from typing import Any, Iterator
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthenticatedUser,
    get_current_user,
    get_document_for_user,
    require_admin,
    require_reviewer,
)
from app.database.session import get_db
from app.models.core import Document, Project
from app.models.staging import (
    ExtractionJob,
    ExtractedFact,
    ExtractedGeometry,
    ExtractedTable,
    ExtractedTextBlock,
    ReviewDecision,
    SourceEvidence,
)
from app.schemas.reviews import (
    BatchApproveItemRef,
    BatchApproveRequest,
    BatchApproveResponse,
    BatchApproveSkipped,
    PendingReviewRef,
    ReviewActionRequest,
    ReviewCorrectionRequest,
    ReviewDecisionRead,
    ReviewItemDetail,
    ReviewItemSummary,
    ReviewTargetType,
    SourceEvidenceRead,
)

router = APIRouter(prefix="/api/reviews", tags=["reviews"])

_TARGET_MODEL_MAP: dict[ReviewTargetType, type] = {
    ReviewTargetType.FACT: ExtractedFact,
    ReviewTargetType.TABLE: ExtractedTable,
    ReviewTargetType.TEXT_BLOCK: ExtractedTextBlock,
    ReviewTargetType.GEOMETRY: ExtractedGeometry,
}
_BATCH_APPROVE_CHUNK_SIZE = 5000


def _chunks(values: list[Any], size: int) -> Iterator[list[Any]]:
    for start in range(0, len(values), size):
        yield values[start : start + size]


def _extract_raw_payload(target_type: ReviewTargetType, obj: Any) -> dict[str, Any]:
    if target_type == ReviewTargetType.FACT:
        return {
            "fact_type": obj.fact_type,
            "parameter_name": obj.parameter_name,
            "raw_value": obj.raw_value,
            "numeric_value": obj.numeric_value,
            "unit": obj.unit,
            "context": obj.context,
        }
    if target_type == ReviewTargetType.TABLE:
        return {
            "page_number": obj.page_number,
            "sheet_name": obj.sheet_name,
            "table_number": obj.table_number,
            "headers": obj.headers,
            "rows": obj.rows,
            "row_count": obj.row_count,
            "col_count": obj.col_count,
        }
    if target_type == ReviewTargetType.TEXT_BLOCK:
        return {
            "page_number": obj.page_number,
            "block_index": obj.block_index,
            "section_heading": obj.section_heading,
            "text": obj.text,
        }
    return {
        "feature_name": obj.feature_name,
        "geometry_type": obj.geometry_type,
        "wkt": obj.wkt,
        "srid": obj.srid,
        "properties": obj.properties,
    }


def _get_target_or_404(db: Session, target_type: ReviewTargetType, item_id: uuid.UUID) -> Any:
    model_cls = _TARGET_MODEL_MAP[target_type]
    obj = db.get(model_cls, item_id)
    if obj is None:
        raise HTTPException(status_code=404, detail=f"{target_type.value} item not found")
    return obj


def _to_summary(
    db: Session,
    target_type: ReviewTargetType,
    obj: Any,
    doc: Document | None = None,
    evidence: SourceEvidence | None = None,
) -> ReviewItemSummary:
    if doc is None:
        doc = db.get(Document, obj.document_id)
    if evidence is None and obj.evidence_id:
        evidence = db.get(SourceEvidence, obj.evidence_id)
    return ReviewItemSummary(
        target_type=target_type,
        item_id=obj.id,
        document_id=obj.document_id,
        document_code=doc.document_code if doc else "UNKNOWN",
        filename=doc.filename if doc else "UNKNOWN",
        review_status=obj.review_status,
        confidence=obj.confidence,
        extraction_method=obj.extraction_method,
        raw_payload=_extract_raw_payload(target_type, obj),
        corrected_payload=obj.corrected_payload,
        evidence=SourceEvidenceRead.model_validate(evidence) if evidence else None,
    )


@router.get("/pending", response_model=list[ReviewItemSummary])
def list_pending_reviews(
    document_id: uuid.UUID | None = Query(default=None),
    submission_id: uuid.UUID | None = Query(default=None),
    target_type: ReviewTargetType | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0, le=5000),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> list[ReviewItemSummary]:
    """List staging items awaiting human review or correction."""
    types_to_query = [target_type] if target_type else list(ReviewTargetType)
    doc_ids_filter: set[uuid.UUID] | None = None

    if submission_id is not None:
        doc_ids_filter = set(
            db.scalars(select(Document.id).where(Document.submission_id == submission_id))
        )
        if not doc_ids_filter:
            return []
    if user.role != "admin":
        owned_document_ids = set(
            db.scalars(
                select(Document.id)
                .join(Project, Project.id == Document.project_id)
                .where(Project.owner_user_id == user.user_id)
            )
        )
        if document_id is not None and document_id not in owned_document_ids:
            return []
        doc_ids_filter = (
            owned_document_ids
            if doc_ids_filter is None
            else doc_ids_filter.intersection(owned_document_ids)
        )
        if not doc_ids_filter:
            return []

    pending_items: list[tuple[ReviewTargetType, Any]] = []

    for t_type in types_to_query:
        model_cls = _TARGET_MODEL_MAP[t_type]
        latest_completed_job_id = (
            select(ExtractionJob.id)
            .where(
                ExtractionJob.document_id == model_cls.document_id,
                ExtractionJob.status == "COMPLETED",
            )
            .order_by(ExtractionJob.created_at.desc(), ExtractionJob.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        stmt = select(model_cls).where(
            model_cls.review_status.in_(["PENDING_REVIEW", "NEEDS_CORRECTION"]),
            model_cls.extraction_job_id == latest_completed_job_id,
        )
        if document_id is not None:
            stmt = stmt.where(model_cls.document_id == document_id)
        if doc_ids_filter is not None:
            stmt = stmt.where(model_cls.document_id.in_(doc_ids_filter))

        stmt = (
            stmt.order_by(model_cls.created_at.asc(), model_cls.id.asc())
            .limit(offset + limit)
        )
        pending_items.extend((t_type, obj) for obj in db.scalars(stmt))

    pending_items.sort(
        key=lambda item: (item[1].created_at, item[0].value, str(item[1].id))
    )
    page_items = pending_items[offset : offset + limit]
    if not page_items:
        return []

    document_ids = {obj.document_id for _, obj in page_items}
    evidence_ids = {obj.evidence_id for _, obj in page_items if obj.evidence_id}
    document_cache = {
        document.id: document
        for document in db.scalars(select(Document).where(Document.id.in_(document_ids)))
    }
    evidence_cache = {
        evidence.id: evidence
        for evidence in db.scalars(
            select(SourceEvidence).where(SourceEvidence.id.in_(evidence_ids))
        )
    }
    return [
        _to_summary(
            db,
            item_type,
            obj,
            document_cache.get(obj.document_id),
            evidence_cache.get(obj.evidence_id),
        )
        for item_type, obj in page_items
    ]


@router.get("/pending/refs", response_model=list[PendingReviewRef])
def list_pending_review_refs(
    submission_id: uuid.UUID | None = Query(default=None),
    target_type: ReviewTargetType | None = Query(default=None),
    min_confidence: float | None = Query(default=None, ge=0.0, le=1.0),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> list[PendingReviewRef]:
    """Return only identifiers for pending records in a selection scope."""
    doc_ids_filter: set[uuid.UUID] | None = None
    if submission_id is not None:
        doc_ids_filter = set(
            db.scalars(select(Document.id).where(Document.submission_id == submission_id))
        )
        if not doc_ids_filter:
            return []

    if user.role != "admin":
        owned_document_ids = set(
            db.scalars(
                select(Document.id)
                .join(Project, Project.id == Document.project_id)
                .where(Project.owner_user_id == user.user_id)
            )
        )
        doc_ids_filter = (
            owned_document_ids
            if doc_ids_filter is None
            else doc_ids_filter.intersection(owned_document_ids)
        )
        if not doc_ids_filter:
            return []

    types_to_query = [target_type] if target_type else list(ReviewTargetType)
    refs: list[PendingReviewRef] = []
    for item_type in types_to_query:
        model_cls = _TARGET_MODEL_MAP[item_type]
        latest_completed_job_id = (
            select(ExtractionJob.id)
            .where(
                ExtractionJob.document_id == model_cls.document_id,
                ExtractionJob.status == "COMPLETED",
            )
            .order_by(ExtractionJob.created_at.desc(), ExtractionJob.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        statement = select(model_cls.id).where(
            model_cls.review_status.in_(["PENDING_REVIEW", "NEEDS_CORRECTION"]),
            model_cls.extraction_job_id == latest_completed_job_id,
        )
        if doc_ids_filter is not None:
            statement = statement.where(model_cls.document_id.in_(doc_ids_filter))
        if min_confidence is not None:
            statement = statement.where(model_cls.confidence >= min_confidence)
        refs.extend(
            PendingReviewRef(target_type=item_type, item_id=item_id)
            for item_id in db.scalars(statement)
        )
    return refs


@router.get("/monitor", response_model=list[ReviewItemSummary])
def list_reviewed_records_for_admin(
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(require_admin),
) -> list[ReviewItemSummary]:
    """List reviewed records across all DPRs for the read-only administrator monitor."""
    reviewed_items: list[tuple[ReviewTargetType, Any]] = []
    for target_type, model_cls in _TARGET_MODEL_MAP.items():
        latest_completed_job_id = (
            select(ExtractionJob.id)
            .where(
                ExtractionJob.document_id == model_cls.document_id,
                ExtractionJob.status == "COMPLETED",
            )
            .order_by(ExtractionJob.created_at.desc(), ExtractionJob.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        statement = (
            select(model_cls)
            .where(
                model_cls.review_status.notin_(["PENDING_REVIEW", "NEEDS_CORRECTION"]),
                model_cls.extraction_job_id == latest_completed_job_id,
            )
            .order_by(model_cls.created_at.desc(), model_cls.id)
            .limit(limit)
        )
        reviewed_items.extend((target_type, item) for item in db.scalars(statement))

    reviewed_items.sort(
        key=lambda item: (item[1].created_at, item[0].value, str(item[1].id)),
        reverse=True,
    )
    document_cache: dict[uuid.UUID, Document] = {}
    results: list[ReviewItemSummary] = []
    for target_type, item in reviewed_items[:limit]:
        if item.document_id not in document_cache:
            document = db.get(Document, item.document_id)
            if document:
                document_cache[item.document_id] = document
        results.append(_to_summary(db, target_type, item, document_cache.get(item.document_id)))
    return results


@router.get("/{target_type}/{item_id}", response_model=ReviewItemDetail)
def get_review_item(
    target_type: ReviewTargetType,
    item_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(get_current_user),
) -> ReviewItemDetail:
    """View a staging extraction item with its immutable evidence and audit history."""
    obj = _get_target_or_404(db, target_type, item_id)
    if user.role == "admin" and obj.review_status in {"PENDING_REVIEW", "NEEDS_CORRECTION"}:
        raise HTTPException(status_code=404, detail="Reviewed record not found")
    get_document_for_user(db, obj.document_id, user)
    summary = _to_summary(db, target_type, obj)
    history = list(
        db.scalars(
            select(ReviewDecision)
            .where(
                ReviewDecision.target_type == target_type.value,
                ReviewDecision.target_id == item_id,
            )
            .order_by(ReviewDecision.created_at.asc())
        )
    )
    return ReviewItemDetail(
        **summary.model_dump(),
        history=[ReviewDecisionRead.model_validate(h) for h in history],
    )


@router.patch("/{target_type}/{item_id}", response_model=ReviewItemDetail)
def correct_review_item(
    target_type: ReviewTargetType,
    item_id: uuid.UUID,
    payload: ReviewCorrectionRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> ReviewItemDetail:
    """Record a human correction without overwriting the raw extracted fields."""
    obj = _get_target_or_404(db, target_type, item_id)
    get_document_for_user(db, obj.document_id, user)
    original_snapshot = _extract_raw_payload(target_type, obj)

    obj.corrected_payload = payload.corrected_payload
    obj.review_status = "NEEDS_CORRECTION"
    db.add(
        ReviewDecision(
            document_id=obj.document_id,
            target_type=target_type.value,
            target_id=obj.id,
            decision="CORRECTED",
            reviewer_id=str(user.user_id),
            original_value=original_snapshot,
            corrected_value=payload.corrected_payload,
            reason=payload.reason,
        )
    )
    db.commit()
    db.refresh(obj)
    return get_review_item(target_type, item_id, db, user)


def _apply_status_decision(
    db: Session,
    target_type: ReviewTargetType,
    item_id: uuid.UUID,
    new_status: str,
    decision_label: str,
    payload: ReviewActionRequest,
    user: AuthenticatedUser,
) -> ReviewItemDetail:
    obj = _get_target_or_404(db, target_type, item_id)
    get_document_for_user(db, obj.document_id, user)
    obj.review_status = new_status
    db.add(
        ReviewDecision(
            document_id=obj.document_id,
            target_type=target_type.value,
            target_id=obj.id,
            decision=decision_label,
            reviewer_id=str(user.user_id),
            original_value=_extract_raw_payload(target_type, obj),
            corrected_value=obj.corrected_payload,
            reason=payload.reason,
        )
    )
    db.commit()
    db.refresh(obj)
    return get_review_item(target_type, item_id, db, user)


@router.post("/{target_type}/{item_id}/approve", response_model=ReviewItemDetail)
def approve_review_item(
    target_type: ReviewTargetType,
    item_id: uuid.UUID,
    payload: ReviewActionRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> ReviewItemDetail:
    """Approve an extracted (or corrected) staging record."""
    return _apply_status_decision(
        db, target_type, item_id, "APPROVED", "APPROVED", payload, user
    )


@router.post("/{target_type}/{item_id}/reject", response_model=ReviewItemDetail)
def reject_review_item(
    target_type: ReviewTargetType,
    item_id: uuid.UUID,
    payload: ReviewActionRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> ReviewItemDetail:
    """Reject an invalid staging record so it is never published."""
    return _apply_status_decision(
        db, target_type, item_id, "REJECTED", "REJECTED", payload, user
    )


@router.post("/{target_type}/{item_id}/reextract", response_model=ReviewItemDetail)
def request_reextraction(
    target_type: ReviewTargetType,
    item_id: uuid.UUID,
    payload: ReviewActionRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> ReviewItemDetail:
    """Flag a staging record for re-extraction."""
    return _apply_status_decision(
        db,
        target_type,
        item_id,
        "REEXTRACTION_REQUESTED",
        "REEXTRACTION_REQUESTED",
        payload,
        user,
    )


@router.post("/batch-approve", response_model=BatchApproveResponse)
def batch_approve_items(
    payload: BatchApproveRequest,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer),
) -> BatchApproveResponse:
    """Batch-approve selected items only if they pass the configurable confidence quality gate."""
    approved_ids: list[uuid.UUID] = []
    skipped: list[BatchApproveSkipped] = []

    refs_by_type: dict[ReviewTargetType, dict[uuid.UUID, BatchApproveItemRef]] = {}
    for ref in payload.items:
        refs_by_type.setdefault(ref.target_type, {})[ref.item_id] = ref

    for target_type, refs_by_id in refs_by_type.items():
        model_cls = _TARGET_MODEL_MAP[target_type]
        refs = list(refs_by_id.values())
        for ref_chunk in _chunks(refs, _BATCH_APPROVE_CHUNK_SIZE):
            item_ids = {ref.item_id for ref in ref_chunk}
            objects_by_id = {
                obj.id: obj
                for obj in db.scalars(
                    select(model_cls).where(model_cls.id.in_(item_ids))
                )
            }

            document_ids = {obj.document_id for obj in objects_by_id.values()}
            documents_by_id: dict[uuid.UUID, Document] = {}
            for document_id_chunk in _chunks(
                list(document_ids), _BATCH_APPROVE_CHUNK_SIZE
            ):
                document_statement = (
                    select(Document)
                    .join(Project, Project.id == Document.project_id)
                    .where(Document.id.in_(document_id_chunk))
                )
                if user.role != "admin":
                    document_statement = document_statement.where(
                        Project.owner_user_id == user.user_id
                    )
                documents_by_id.update(
                    {
                        document.id: document
                        for document in db.scalars(document_statement)
                    }
                )

            for ref in ref_chunk:
                obj = objects_by_id.get(ref.item_id)
                if obj is None:
                    skipped.append(
                        BatchApproveSkipped(
                            target_type=ref.target_type,
                            item_id=ref.item_id,
                            reason="Item not found",
                        )
                    )
                    continue
                if obj.document_id not in documents_by_id:
                    raise HTTPException(status_code=404, detail="Document not found")
                if obj.review_status == "REJECTED":
                    skipped.append(
                        BatchApproveSkipped(
                            target_type=ref.target_type,
                            item_id=ref.item_id,
                            reason="Item is REJECTED",
                        )
                    )
                    continue
                if obj.review_status not in {"PENDING_REVIEW", "NEEDS_CORRECTION"}:
                    skipped.append(
                        BatchApproveSkipped(
                            target_type=ref.target_type,
                            item_id=ref.item_id,
                            reason=f"Item is no longer pending ({obj.review_status})",
                        )
                    )
                    continue
                if obj.confidence < payload.min_confidence:
                    skipped.append(
                        BatchApproveSkipped(
                            target_type=ref.target_type,
                            item_id=ref.item_id,
                            reason=f"Confidence {obj.confidence:.2f} below gate {payload.min_confidence:.2f}",
                        )
                    )
                    continue

                obj.review_status = "APPROVED"
                db.add(
                    ReviewDecision(
                        document_id=obj.document_id,
                        target_type=ref.target_type.value,
                        target_id=obj.id,
                        decision="APPROVED",
                        reviewer_id=str(user.user_id),
                        original_value=_extract_raw_payload(ref.target_type, obj),
                        corrected_value=obj.corrected_payload,
                        reason=payload.reason,
                    )
                )
                approved_ids.append(obj.id)

            db.flush()

    db.commit()
    return BatchApproveResponse(
        approved_count=len(approved_ids),
        skipped_count=len(skipped),
        approved_ids=approved_ids,
        skipped=skipped,
    )
