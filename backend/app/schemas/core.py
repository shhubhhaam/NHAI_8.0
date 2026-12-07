from datetime import datetime
from enum import StrEnum
import uuid

from pydantic import BaseModel, ConfigDict, Field


class DocumentType(StrEnum):
    """Canonical DPR document classifications."""

    MAIN_DPR = "MAIN_DPR"
    PAVEMENT_REPORT = "PAVEMENT_REPORT"
    TRAFFIC_REPORT = "TRAFFIC_REPORT"
    SCHEDULE_A = "SCHEDULE_A"
    SCHEDULE_B = "SCHEDULE_B"
    SCHEDULE_C = "SCHEDULE_C"
    SCHEDULE_D = "SCHEDULE_D"
    CURVE_REPORT = "CURVE_REPORT"
    ALIGNMENT = "ALIGNMENT"
    ENGINEERING_DRAWING = "ENGINEERING_DRAWING"
    TYPICAL_CROSS_SECTION = "TYPICAL_CROSS_SECTION"
    BOQ_ESTIMATE = "BOQ_ESTIMATE"
    PATSC_PRESENTATION = "PATSC_PRESENTATION"
    GEOTECH_INVESTIGATION = "GEOTECH_INVESTIGATION"
    HYDROLOGY_DRAINAGE = "HYDROLOGY_DRAINAGE"
    ROAD_SAFETY_AUDIT = "ROAD_SAFETY_AUDIT"
    ENVIRONMENT_FOREST = "ENVIRONMENT_FOREST"
    UNCLASSIFIED = "UNCLASSIFIED"


class ProjectCreate(BaseModel):
    project_code: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=255)
    highway_number: str | None = Field(default=None, max_length=64)
    state: str | None = Field(default=None, max_length=128)
    description: str | None = None


class ProjectUpdate(BaseModel):
    project_code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    highway_number: str | None = Field(default=None, max_length=64)
    state: str | None = Field(default=None, max_length=128)
    description: str | None = None


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_code: str
    name: str
    highway_number: str | None
    state: str | None
    description: str | None
    created_at: datetime
    updated_at: datetime


class SubmissionCreate(BaseModel):
    project_id: uuid.UUID
    submission_code: str = Field(..., min_length=1, max_length=64)
    submission_revision: str = Field(..., min_length=1, max_length=32)
    notes: str | None = None


class SubmissionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    submission_code: str
    submission_revision: str
    status: str
    notes: str | None
    created_at: datetime
    updated_at: datetime


class ProjectSubmissionRead(SubmissionRead):
    document_count: int


class ProjectDeleteResult(BaseModel):
    project_id: uuid.UUID
    deleted_submissions: int
    deleted_documents: int
    deleted_files: int
    cleanup_pending: bool


class DocumentCategoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    label: str
    sort_order: int


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    submission_id: uuid.UUID
    document_code: str
    filename: str
    document_type: str
    classification_confidence: float | None
    classification_method: str | None
    file_hash: str
    file_size: int
    extension: str
    mime_type: str
    storage_path: str
    is_duplicate: bool
    duplicate_of_document_id: uuid.UUID | None
    status: str
    uploaded_at: datetime
    created_at: datetime
    updated_at: datetime


class DocumentUploadResult(BaseModel):
    submission_id: uuid.UUID
    total_uploaded: int
    duplicates_detected: int
    documents: list[DocumentRead]


class DocumentDeleteResult(BaseModel):
    document_id: uuid.UUID
    filename: str
    cleanup_pending: bool


class DocumentClassificationUpdate(BaseModel):
    document_type: str = Field(..., min_length=1, max_length=64)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    reason: str | None = None


class SubmissionStatusRead(BaseModel):
    submission_id: uuid.UUID
    project_id: uuid.UUID
    submission_code: str
    submission_revision: str
    status: str
    total_documents: int
    duplicate_documents: int
    unclassified_documents: int
    documents_by_type: dict[str, int]
    documents_by_status: dict[str, int]
