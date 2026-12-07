from collections import Counter
from datetime import datetime
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import (
    AuthenticatedUser,
    get_current_user,
    get_submission_for_user,
)
from app.database.session import get_db
from app.models.core import Submission
from app.models.engineering import BoqItem, ChainageSection, PavementRecord
from app.models.core import Document
from app.models.verification import VerificationResult
from app.verification.engine import run_verification_for_submission

router = APIRouter(prefix="/api/verification", tags=["verification"])

_ACTION_STATUSES = {"FAIL", "REVIEW", "NOT PROVIDED"}


class VerificationEvidenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    file_name: str
    page: str | None
    section_or_drawing: str | None
    quote_or_data: str


class VerificationResultRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    check_id: str
    check_name: str
    status: str
    severity: str
    observation: str
    expected_requirement: str
    observed_value: str
    expected_value: str
    method: str
    confidence: float
    assumptions: list[str]
    limitations: list[str]
    recommended_action: str
    requires_engineer_review: bool
    created_at: datetime | None = None
    evidences: list[VerificationEvidenceRead]


class VerificationCoverage(BaseModel):
    documents: int
    pavement_records: int
    chainage_sections: int
    boq_items: int
    published_data_available: bool
    submission_status: str


class VerificationSummaryResponse(BaseModel):
    submission_id: uuid.UUID
    total_findings: int
    action_required_count: int
    outcome: str  # CLEAR | NEEDS_ATTENTION | INCOMPLETE
    pilot_note: str
    coverage: VerificationCoverage
    by_status: dict[str, int]
    by_severity: dict[str, int]
    run_at: datetime | None = None
    findings: list[VerificationResultRead]


class VerificationReportResponse(BaseModel):
    submission_id: uuid.UUID
    markdown_report: str
    by_status: dict[str, int]
    by_severity: dict[str, int]


def require_reviewer_or_admin(
    user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    if user.role not in {"reviewer", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This action is available to reviewers and administrators only.",
        )
    return user


def _derive_outcome(results: list[VerificationResult], published_data_available: bool) -> str:
    statuses = {r.status for r in results}
    if any(r.status == "FAIL" for r in results):
        return "NEEDS_ATTENTION"
    if not published_data_available or "NOT PROVIDED" in statuses or "REVIEW" in statuses:
        return "INCOMPLETE"
    if any(r.status == "NOT VERIFIABLE" for r in results):
        return "INCOMPLETE"
    return "CLEAR"


def _coverage_for_submission(db: Session, submission: Submission) -> VerificationCoverage:
    docs = list(db.scalars(select(Document).where(Document.submission_id == submission.id)))
    pavement = list(
        db.scalars(select(PavementRecord).where(PavementRecord.submission_id == submission.id))
    )
    chainage = list(
        db.scalars(select(ChainageSection).where(ChainageSection.submission_id == submission.id))
    )
    boq = list(db.scalars(select(BoqItem).where(BoqItem.submission_id == submission.id)))
    return VerificationCoverage(
        documents=len(docs),
        pavement_records=len(pavement),
        chainage_sections=len(chainage),
        boq_items=len(boq),
        published_data_available=bool(pavement or chainage or boq),
        submission_status=submission.status,
    )


def _build_summary(
    submission: Submission,
    results: list[VerificationResult],
    coverage: VerificationCoverage | None = None,
) -> VerificationSummaryResponse:
    cov = coverage or VerificationCoverage(
        documents=0,
        pavement_records=0,
        chainage_sections=0,
        boq_items=0,
        published_data_available=False,
        submission_status=submission.status,
    )
    action_required = sum(1 for r in results if r.status in _ACTION_STATUSES)
    run_at = max((r.created_at for r in results if r.created_at is not None), default=None)
    return VerificationSummaryResponse(
        submission_id=submission.id,
        total_findings=len(results),
        action_required_count=action_required,
        outcome=_derive_outcome(results, cov.published_data_available),
        pilot_note=(
            "Pilot rule set: completeness, extraction quality, IRC:37 pavement minima, "
            "BOQ arithmetic, and cross-document chainage/layer consistency. "
            "Results change only when documents, approvals, or published engineering data change."
        ),
        coverage=cov,
        by_status=dict(Counter(r.status for r in results)),
        by_severity=dict(Counter(r.severity for r in results)),
        run_at=run_at,
        findings=[VerificationResultRead.model_validate(r) for r in results],
    )


@router.post("/submissions/{submission_id}/run", response_model=VerificationSummaryResponse)
def run_submission_verification(
    submission_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_reviewer_or_admin),
) -> VerificationSummaryResponse:
    """Execute DPR verification checks over verified engineering & document data."""
    sub = get_submission_for_user(db, submission_id, user)

    run = run_verification_for_submission(db=db, submission=sub)
    coverage = VerificationCoverage(
        documents=run.document_count,
        pavement_records=run.pavement_record_count,
        chainage_sections=run.chainage_section_count,
        boq_items=run.boq_item_count,
        published_data_available=run.published_data_available,
        submission_status=run.submission_status,
    )
    return _build_summary(sub, run.results, coverage)


@router.get("/submissions/{submission_id}/results", response_model=VerificationSummaryResponse)
def get_submission_verification_results(
    submission_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(get_current_user),
) -> VerificationSummaryResponse:
    """Retrieve persisted verification findings for a submission."""
    sub = get_submission_for_user(db, submission_id, user)

    results = list(
        db.scalars(
            select(VerificationResult)
            .where(VerificationResult.submission_id == submission_id)
            .order_by(VerificationResult.check_id.asc())
        )
    )
    return _build_summary(sub, results, _coverage_for_submission(db, sub))


@router.get("/submissions/{submission_id}/report", response_model=VerificationReportResponse)
def get_submission_markdown_report(
    submission_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(get_current_user),
) -> VerificationReportResponse:
    """Generate a structured Markdown discrepancy & compliance report for NHAI review."""
    sub = get_submission_for_user(db, submission_id, user)

    results = list(
        db.scalars(
            select(VerificationResult)
            .where(VerificationResult.submission_id == submission_id)
            .order_by(VerificationResult.check_id.asc())
        )
    )
    lines = [
        f"# NHAI DPR Verification Report — {sub.submission_code} ({sub.submission_revision})",
        "",
        f"Submission status: **{sub.status}**",
        f"Total Checks Executed: **{len(results)}**",
        "",
        "_Pilot checks only. Re-run after changing documents, approvals, or published engineering data._",
        "",
    ]
    for r in results:
        lines.extend(
            [
                f"## {r.check_id}: {r.check_name} — `{r.status}` ({r.severity})",
                f"- **Observation:** {r.observation}",
                f"- **Observed:** `{r.observed_value}` | **Expected:** `{r.expected_value}`",
                f"- **Requirement:** {r.expected_requirement}",
                f"- **Recommended Action:** {r.recommended_action}",
            ]
        )
        if r.assumptions:
            lines.append("- **Assumptions:** " + "; ".join(r.assumptions))
        if r.limitations:
            lines.append("- **Limitations:** " + "; ".join(r.limitations))
        if r.evidences:
            lines.append("- **Evidence:**")
            for ev in r.evidences:
                pg = f" (Page {ev.page})" if ev.page else ""
                lines.append(
                    f"  - `{ev.file_name}`{pg} [{ev.section_or_drawing or 'General'}]: {ev.quote_or_data}"
                )
        lines.append("")

    return VerificationReportResponse(
        submission_id=sub.id,
        markdown_report="\n".join(lines),
        by_status=dict(Counter(r.status for r in results)),
        by_severity=dict(Counter(r.severity for r in results)),
    )
