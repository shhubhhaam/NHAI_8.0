from datetime import datetime
from enum import StrEnum
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field


class ReviewTargetType(StrEnum):
    FACT = "FACT"
    TABLE = "TABLE"
    TEXT_BLOCK = "TEXT_BLOCK"
    GEOMETRY = "GEOMETRY"


class SourceEvidenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    page_number: int | None
    sheet_name: str | None
    table_number: int | None
    row_index: int | None
    column_index: int | None
    cell_ref: str | None
    bounding_box: list[float] | None
    raw_text: str | None
    extraction_method: str
    confidence: float


class ReviewDecisionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    target_type: str
    target_id: uuid.UUID
    decision: str
    reviewer_id: str
    original_value: dict[str, Any] | None
    corrected_value: dict[str, Any] | None
    reason: str | None
    created_at: datetime


class ReviewItemSummary(BaseModel):
    target_type: ReviewTargetType
    item_id: uuid.UUID
    document_id: uuid.UUID
    document_code: str
    filename: str
    review_status: str
    confidence: float
    extraction_method: str
    raw_payload: dict[str, Any]
    corrected_payload: dict[str, Any] | None
    evidence: SourceEvidenceRead | None


class PendingReviewRef(BaseModel):
    target_type: ReviewTargetType
    item_id: uuid.UUID


class ReviewItemDetail(ReviewItemSummary):
    history: list[ReviewDecisionRead]


class ReviewCorrectionRequest(BaseModel):
    corrected_payload: dict[str, Any]
    reason: str = Field(..., min_length=1)


class ReviewActionRequest(BaseModel):
    reason: str | None = None


class BatchApproveItemRef(BaseModel):
    target_type: ReviewTargetType
    item_id: uuid.UUID


class BatchApproveRequest(BaseModel):
    items: list[BatchApproveItemRef]
    min_confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    reason: str | None = "Batch approved meeting quality gate"


class BatchApproveSkipped(BaseModel):
    target_type: ReviewTargetType
    item_id: uuid.UUID
    reason: str


class BatchApproveResponse(BaseModel):
    approved_count: int
    skipped_count: int
    approved_ids: list[uuid.UUID]
    skipped: list[BatchApproveSkipped]
