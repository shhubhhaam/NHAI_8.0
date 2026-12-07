from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field


PeerReviewStatus = Literal[
    "PENDING",
    "PASS",
    "REVIEW",
    "NOT PROVIDED",
    "NOT VERIFIABLE",
    "NOT APPLICABLE",
]


class PeerReviewerProfileUpsert(BaseModel):
    rank_or_equivalent: str = Field(..., min_length=2, max_length=128)
    retired_government_officer: bool
    highway_bridge_experience_years: int = Field(..., ge=0, le=80)


class PeerReviewerProfileRead(BaseModel):
    user_id: uuid.UUID
    email: str
    rank_or_equivalent: str
    retired_government_officer: bool
    highway_bridge_experience_years: int
    qualification_status: Literal["PENDING", "VERIFIED", "REJECTED"]
    qualification_review_notes: str | None
    qualification_reviewed_at: datetime | None


class PeerReviewerQualificationReview(BaseModel):
    status: Literal["VERIFIED", "REJECTED"]
    notes: str | None = Field(default=None, max_length=2000)


class PeerReviewAssignmentCreate(BaseModel):
    submission_id: uuid.UUID
    reviewer_user_id: uuid.UUID


class PeerReviewDeclarationRequest(BaseModel):
    has_conflict_of_interest: bool
    involved_in_dpr_preparation: bool
    independence_declaration: str = Field(..., min_length=20, max_length=4000)


class PeerReviewChecklistItemUpdate(BaseModel):
    status: PeerReviewStatus
    observation: str = Field(..., min_length=1, max_length=8000)
    evidence_reference: str | None = Field(default=None, max_length=4000)


class PeerReviewChecklistItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    check_id: str
    check_name: str
    guidance: str
    status: PeerReviewStatus | Literal["PENDING"]
    observation: str | None
    evidence_reference: str | None
    updated_at: datetime


class PeerReviewDocumentRead(BaseModel):
    id: uuid.UUID
    filename: str
    document_type: str
    status: str
    file_url: str


class PeerReviewAssignmentSummary(BaseModel):
    id: uuid.UUID
    submission_id: uuid.UUID
    submission_code: str
    submission_revision: str
    project_code: str
    project_name: str
    reviewer_user_id: uuid.UUID
    reviewer_email: str
    status: Literal["ASSIGNED", "IN_PROGRESS", "SUBMITTED", "CONFLICT_REPORTED"]
    has_conflict_of_interest: bool | None
    involved_in_dpr_preparation: bool | None
    independence_declaration: str | None
    declared_at: datetime | None
    submitted_at: datetime | None
    created_at: datetime


class PeerReviewAssignmentDetail(PeerReviewAssignmentSummary):
    items: list[PeerReviewChecklistItemRead]
    documents: list[PeerReviewDocumentRead]


class PeerReviewSubmissionRead(BaseModel):
    id: uuid.UUID
    submission_code: str
    submission_revision: str
    project_code: str
    project_name: str
    status: str

