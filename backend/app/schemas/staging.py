from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict


class ExtractionJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    submission_id: uuid.UUID
    status: str
    extractor_version: str
    raw_artifact_path: str | None
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class ExtractionBatchJobRead(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    document_code: str
    filename: str
    status: str
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None


class ExtractionBatchRead(BaseModel):
    batch_id: uuid.UUID
    submission_id: uuid.UUID
    total_jobs: int
    completed_jobs: int
    failed_jobs: int
    pending_jobs: int
    running_jobs: int
    jobs: list[ExtractionBatchJobRead]


class ExtractedTextBlockRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    evidence_id: uuid.UUID
    page_number: int
    block_index: int
    section_heading: str | None
    text: str
    bounding_box: list[float] | None
    extraction_method: str
    confidence: float
    review_status: str


class ExtractedTableRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    evidence_id: uuid.UUID
    page_number: int | None
    sheet_name: str | None
    table_number: int
    headers: list[str]
    rows: list[list[str | None]]
    row_count: int
    col_count: int
    extraction_method: str
    confidence: float
    review_status: str


class ExtractedFactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    evidence_id: uuid.UUID
    fact_type: str
    parameter_name: str
    raw_value: str
    numeric_value: float | None
    unit: str | None
    context: dict[str, Any] | None
    extraction_method: str
    confidence: float
    review_status: str


class ExtractionWarningRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    evidence_id: uuid.UUID | None
    check_name: str
    severity: str
    message: str
    details: dict[str, Any] | None


class ExtractedGeometryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    evidence_id: uuid.UUID
    feature_name: str | None
    geometry_type: str
    wkt: str | None
    srid: int
    properties: dict[str, Any] | None
    extraction_method: str
    confidence: float
    review_status: str


class ExtractionResultsRead(BaseModel):
    job: ExtractionJobRead
    text_blocks: list[ExtractedTextBlockRead]
    tables: list[ExtractedTableRead]
    facts: list[ExtractedFactRead]
    geometries: list[ExtractedGeometryRead]
    warnings: list[ExtractionWarningRead]
