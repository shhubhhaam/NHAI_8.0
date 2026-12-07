from collections import defaultdict
from dataclasses import dataclass, field
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.core import Document, Submission
from app.models.engineering import BoqItem, ChainageSection, PavementRecord
from app.models.staging import ExtractionJob, ExtractionWarning
from app.models.verification import VerificationEvidence, VerificationResult

MANDATORY_DPR_TYPES: tuple[str, ...] = (
    "MAIN_DPR",
    "PAVEMENT_REPORT",
    "TRAFFIC_REPORT",
    "SCHEDULE_A",
    "SCHEDULE_B",
    "BOQ_ESTIMATE",
    "ENGINEERING_DRAWING",
)

# Conservative IRC:37 baseline minimum layer thicknesses (mm)
IRC37_MIN_THICKNESS_MM: dict[str, float] = {
    "BITUMINOUS_CONCRETE": 40.0,
    "DENSE_BITUMINOUS_MACADAM": 50.0,
    "WET_MIX_MACADAM": 150.0,
    "GRANULAR_SUB_BASE": 150.0,
    "PAVEMENT_QUALITY_CONCRETE": 250.0,
    "DRY_LEAN_CONCRETE": 150.0,
}

_STATUS_PRIORITY = {
    "FAIL": 0,
    "REVIEW": 1,
    "NOT PROVIDED": 2,
    "NOT VERIFIABLE": 3,
    "NOT APPLICABLE": 4,
    "PASS": 5,
}
_SEVERITY_PRIORITY = {
    "Critical": 0,
    "Major": 1,
    "Minor": 2,
    "Informational": 3,
}


@dataclass
class EvidenceCitation:
    file_name: str
    page: str | None
    section_or_drawing: str | None
    quote_or_data: str
    document_id: uuid.UUID | None = None
    source_evidence_id: uuid.UUID | None = None


@dataclass
class FindingCandidate:
    check_id: str
    check_name: str
    status: str  # PASS | FAIL | REVIEW | NOT PROVIDED | NOT VERIFIABLE | NOT APPLICABLE
    severity: str  # Critical | Major | Minor | Informational
    observation: str
    expected_requirement: str
    observed_value: str
    expected_value: str
    method: str
    confidence: float
    recommended_action: str
    requires_engineer_review: bool = True
    assumptions: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    evidence: list[EvidenceCitation] = field(default_factory=list)


@dataclass
class VerificationRunSummary:
    results: list[VerificationResult]
    document_count: int
    pavement_record_count: int
    chainage_section_count: int
    boq_item_count: int
    published_data_available: bool
    submission_status: str


def _irc37_assumptions() -> list[str]:
    return [
        "IRC:37 minima used here are conservative baseline thicknesses, not a full pavement design check.",
        "Project-specific design traffic (msa), subgrade CBR, and climate may justify different thicknesses.",
    ]


def _sort_candidates(candidates: list[FindingCandidate]) -> list[FindingCandidate]:
    return sorted(
        candidates,
        key=lambda c: (
            _STATUS_PRIORITY.get(c.status, 99),
            _SEVERITY_PRIORITY.get(c.severity, 99),
            c.check_id,
        ),
    )


def _check_completeness(docs: list[Document]) -> FindingCandidate:
    present_types = {d.document_type for d in docs if not d.is_duplicate}
    missing = [t for t in MANDATORY_DPR_TYPES if t not in present_types]
    ev = [
        EvidenceCitation(
            file_name=d.filename,
            page=None,
            section_or_drawing=d.document_type,
            quote_or_data=f"Registered as {d.document_code} ({d.status})",
            document_id=d.id,
        )
        for d in docs
    ]
    if not missing:
        return FindingCandidate(
            check_id="CHK-01",
            check_name="DPR Completeness",
            status="PASS",
            severity="Informational",
            observation="All core DPR reports, schedules, BOQ, and drawings are present.",
            expected_requirement="Mandatory DPR package documents registered in submission.",
            observed_value=f"{len(present_types)} document types present",
            expected_value=", ".join(MANDATORY_DPR_TYPES),
            method="Rule-based",
            confidence=0.98,
            recommended_action="Proceed with technical checks.",
            requires_engineer_review=False,
            assumptions=[
                "Mandatory set is the core NHAI DPR package used by this pilot (CHK-01).",
            ],
            limitations=[
                "Optional annexures (RSA, EIA, geotech, hydrology) are not required by this check.",
            ],
            evidence=ev,
        )
    return FindingCandidate(
        check_id="CHK-01",
        check_name="DPR Completeness",
        status="NOT PROVIDED",
        severity="Major",
        observation=f"Missing {len(missing)} expected DPR document type(s): {', '.join(missing)}.",
        expected_requirement="Core DPR submission checklist requires reports, schedules, BOQ, and drawings.",
        observed_value=", ".join(sorted(present_types)) or "None",
        expected_value=", ".join(MANDATORY_DPR_TYPES),
        method="Rule-based",
        confidence=0.95,
        recommended_action="Upload missing DPR documents or confirm if not applicable to project scope.",
        requires_engineer_review=True,
        assumptions=[
            "Document types come from filename/content classification at upload time.",
        ],
        limitations=[
            "Misclassified files can make this check look incomplete even when content exists.",
        ],
        evidence=ev,
    )


def _check_document_quality(db: Session, docs: list[Document]) -> FindingCandidate:
    dup_docs = [d for d in docs if d.is_duplicate]
    doc_ids = [d.id for d in docs]
    latest_jobs: dict[uuid.UUID, ExtractionJob] = {}
    if doc_ids:
        jobs = db.scalars(
            select(ExtractionJob)
            .where(ExtractionJob.document_id.in_(doc_ids))
            .order_by(
                ExtractionJob.created_at.desc(),
                ExtractionJob.started_at.desc(),
                ExtractionJob.id.desc(),
            )
        )
        for job in jobs:
            latest_jobs.setdefault(job.document_id, job)

    failed_docs = [
        d
        for d in docs
        if d.status == "EXTRACTION_FAILED"
        or (
            latest_jobs.get(d.id) is not None
            and latest_jobs[d.id].status == "FAILED"
        )
    ]
    pending_statuses = {"REGISTERED", "EXTRACTION_QUEUED", "EXTRACTING"}
    pending_docs = [
        d
        for d in docs
        if d.status in pending_statuses
        or (
            latest_jobs.get(d.id) is not None
            and latest_jobs[d.id].status in {"PENDING", "RUNNING"}
        )
    ]
    latest_job_ids = [job.id for job in latest_jobs.values()]
    err_warnings = (
        list(
            db.scalars(
                select(ExtractionWarning).where(
                    ExtractionWarning.extraction_job_id.in_(latest_job_ids),
                    ExtractionWarning.severity == "ERROR",
                )
            )
        )
        if latest_job_ids
        else []
    )
    ev: list[EvidenceCitation] = [
        EvidenceCitation(
            file_name=d.filename,
            page=None,
            section_or_drawing="Document Registry",
            quote_or_data=f"{d.document_code}: status={d.status}, is_duplicate={d.is_duplicate}",
            document_id=d.id,
        )
        for d in (dup_docs + failed_docs + pending_docs)
    ]
    ev.extend(
        EvidenceCitation(
            file_name=next(
                (doc.filename for doc in docs if doc.id == warning.document_id),
                str(warning.document_id),
            ),
            page=None,
            section_or_drawing=warning.check_name,
            quote_or_data=warning.message,
            document_id=warning.document_id,
            source_evidence_id=warning.evidence_id,
        )
        for warning in err_warnings
    )
    quality_assumptions = [
        "Quality is inferred from registry status, latest extraction job, and ERROR-level warnings.",
    ]
    quality_limitations = [
        "This is not an OCR readability or scan-quality assessment of PDF pages.",
    ]
    if not docs:
        return FindingCandidate(
            check_id="CHK-02",
            check_name="Document Quality",
            status="NOT PROVIDED",
            severity="Major",
            observation="No documents are registered for extraction-quality review.",
            expected_requirement="Submitted DPR files must be registered, unique, and extracted without errors.",
            observed_value="0 documents registered",
            expected_value="At least 1 registered document",
            method="Rule-based",
            confidence=0.99,
            recommended_action="Upload the DPR documents before running quality checks.",
            requires_engineer_review=True,
            assumptions=quality_assumptions,
            limitations=quality_limitations,
        )

    if dup_docs or failed_docs or pending_docs or err_warnings:
        actions: list[str] = []
        if pending_docs:
            actions.append("complete extraction for all registered documents")
        if failed_docs or err_warnings:
            actions.append("resolve failed extractions and extraction errors")
        if dup_docs:
            actions.append("remove duplicate files")
        return FindingCandidate(
            check_id="CHK-02",
            check_name="Document Quality",
            status="REVIEW",
            severity="Major" if (failed_docs or err_warnings) else "Minor",
            observation=(
                f"Detected {len(dup_docs)} duplicate file(s), {len(failed_docs)} failed extraction(s), "
                f"{len(pending_docs)} pending extraction(s), and {len(err_warnings)} extraction error warning(s)."
            ),
            expected_requirement="All uploaded DPR files must be unique and have completed extraction without errors.",
            observed_value=(
                f"duplicates={len(dup_docs)}, failed={len(failed_docs)}, "
                f"pending={len(pending_docs)}, errors={len(err_warnings)}"
            ),
            expected_value="duplicates=0, failed=0, pending=0, errors=0",
            method="Rule-based",
            confidence=0.99,
            recommended_action="; ".join(actions).capitalize() + ".",
            requires_engineer_review=True,
            assumptions=quality_assumptions,
            limitations=quality_limitations,
            evidence=ev,
        )
    return FindingCandidate(
        check_id="CHK-02",
        check_name="Document Quality",
        status="PASS",
        severity="Informational",
        observation="All registered documents are unique and completed extraction without ERROR warnings.",
        expected_requirement="No duplicate hashes or failed/pending extractions.",
        observed_value="0 duplicates, 0 extraction errors",
        expected_value="0 duplicates, 0 extraction errors",
        method="Rule-based",
        confidence=0.99,
        recommended_action="No action required.",
        requires_engineer_review=False,
        assumptions=quality_assumptions,
        limitations=quality_limitations,
        evidence=[
            EvidenceCitation(
                file_name=d.filename,
                page=None,
                section_or_drawing="Document Registry",
                quote_or_data=f"{d.document_code}: status={d.status}, is_duplicate={d.is_duplicate}",
                document_id=d.id,
            )
            for d in docs
        ],
    )


def _check_pavement_thickness(
    pavement_records: list[PavementRecord], doc_map: dict[uuid.UUID, Document]
) -> list[FindingCandidate]:
    if not pavement_records:
        return [
            FindingCandidate(
                check_id="CHK-12",
                check_name="Pavement Design",
                status="NOT PROVIDED",
                severity="Minor",
                observation="No approved & published pavement layer thickness records available.",
                expected_requirement="Approved pavement layer thicknesses in engineering.pavement_records.",
                observed_value="0 records",
                expected_value="At least 1 pavement layer record",
                method="Rule-based",
                confidence=0.95,
                recommended_action="Complete Stage 1 review and Stage 2 publish for Pavement Design Report.",
                requires_engineer_review=True,
                assumptions=_irc37_assumptions(),
                limitations=[
                    "Technical pavement checks only run after approve + publish.",
                ],
            )
        ]

    findings: list[FindingCandidate] = []
    for rec in pavement_records:
        min_req = IRC37_MIN_THICKNESS_MM.get(rec.layer_name)
        doc = doc_map.get(rec.document_id)
        fname = doc.filename if doc else str(rec.document_id)
        check_id = f"CHK-12-{rec.layer_name}"
        ev = [
            EvidenceCitation(
                file_name=fname,
                page=str(rec.source_page) if rec.source_page else None,
                section_or_drawing=rec.layer_name,
                quote_or_data=f"{rec.layer_name}: {rec.value} {rec.unit} (original: {rec.original_value})",
                document_id=rec.document_id,
                source_evidence_id=rec.evidence_id,
            )
        ]
        if min_req is None:
            findings.append(
                FindingCandidate(
                    check_id=check_id,
                    check_name=f"Pavement Design — {rec.layer_name}",
                    status="NOT VERIFIABLE",
                    severity="Informational",
                    observation=f"No baseline minimum configured for layer {rec.layer_name}.",
                    expected_requirement="Applicable IRC:37 / project specification minimum.",
                    observed_value=f"{rec.value} {rec.unit}",
                    expected_value="Not established",
                    method="Rule-based",
                    confidence=0.90,
                    recommended_action="Verify against project-specific pavement design calculations.",
                    assumptions=_irc37_assumptions(),
                    limitations=[
                        f"Layer {rec.layer_name} is outside the hard-coded IRC:37 baseline table.",
                    ],
                    evidence=ev,
                )
            )
        elif rec.value < min_req:
            findings.append(
                FindingCandidate(
                    check_id=check_id,
                    check_name=f"Pavement Design — {rec.layer_name}",
                    status="FAIL",
                    severity="Critical",
                    observation=(
                        f"{rec.layer_name} thickness ({rec.value} {rec.unit}) is below "
                        f"IRC:37 baseline minimum ({min_req} mm)."
                    ),
                    expected_requirement=f"IRC:37 baseline minimum for {rec.layer_name} >= {min_req} mm",
                    observed_value=f"{rec.value} {rec.unit}",
                    expected_value=f">= {min_req} mm",
                    method="Rule-based",
                    confidence=0.97,
                    recommended_action=f"Increase {rec.layer_name} thickness to >= {min_req} mm or justify in design.",
                    requires_engineer_review=True,
                    assumptions=_irc37_assumptions(),
                    limitations=[
                        "Does not recompute structural number or design traffic adequacy.",
                    ],
                    evidence=ev,
                )
            )
        else:
            findings.append(
                FindingCandidate(
                    check_id=check_id,
                    check_name=f"Pavement Design — {rec.layer_name}",
                    status="PASS",
                    severity="Informational",
                    observation=f"{rec.layer_name} thickness ({rec.value} {rec.unit}) meets IRC:37 baseline (>= {min_req} mm).",
                    expected_requirement=f"IRC:37 baseline minimum >= {min_req} mm",
                    observed_value=f"{rec.value} {rec.unit}",
                    expected_value=f">= {min_req} mm",
                    method="Rule-based",
                    confidence=0.97,
                    recommended_action="No action required.",
                    requires_engineer_review=False,
                    assumptions=_irc37_assumptions(),
                    limitations=[
                        "Pass means baseline thickness only; full IRC design verification is out of scope.",
                    ],
                    evidence=ev,
                )
            )
    return findings


def _check_boq_arithmetic(
    boq_items: list[BoqItem], doc_map: dict[uuid.UUID, Document]
) -> FindingCandidate:
    verifiable = [b for b in boq_items if b.rate_inr is not None and b.amount_inr is not None]
    incomplete = [b for b in boq_items if b.rate_inr is None or b.amount_inr is None]
    boq_assumptions = [
        "Arithmetic uses published quantity × rate_inr compared to amount_inr.",
        "Rounding tolerance is ₹1.00 absolute difference.",
    ]
    boq_limitations = [
        "Does not validate item codes, specifications, or estimate totals against abstract of cost.",
    ]
    if not verifiable:
        return FindingCandidate(
            check_id="CHK-26",
            check_name="BOQ Arithmetic Verification",
            status="NOT VERIFIABLE",
            severity="Informational",
            observation=(
                f"No published BOQ items contain quantity, rate, and amount together; "
                f"{len(incomplete)} item(s) are incomplete."
            ),
            expected_requirement="quantity * rate_inr == amount_inr within rounding tolerance.",
            observed_value=f"{len(incomplete)} incomplete item(s) out of {len(boq_items)} published",
            expected_value="Complete quantity, rate, and amount",
            method="Rule-based",
            confidence=0.95,
            recommended_action="Ensure BOQ rate and amount columns are reviewed and published.",
            requires_engineer_review=True,
            assumptions=boq_assumptions,
            limitations=boq_limitations,
            evidence=[
                EvidenceCitation(
                    file_name=doc_map[item.document_id].filename
                    if item.document_id in doc_map
                    else str(item.document_id),
                    page=str(item.source_page) if item.source_page else None,
                    section_or_drawing=item.item_code or item.description[:60],
                    quote_or_data=(
                        f"quantity={item.quantity}, rate={item.rate_inr}, amount={item.amount_inr}"
                    ),
                    document_id=item.document_id,
                    source_evidence_id=item.evidence_id,
                )
                for item in incomplete
            ],
        )

    mismatches: list[EvidenceCitation] = []
    verified_evidence: list[EvidenceCitation] = []
    for item in verifiable:
        expected_amt = round(item.quantity * (item.rate_inr or 0.0), 2)
        doc = doc_map.get(item.document_id)
        citation = EvidenceCitation(
            file_name=doc.filename if doc else str(item.document_id),
            page=str(item.source_page) if item.source_page else None,
            section_or_drawing=item.item_code or item.description[:60],
            quote_or_data=(
                f"qty={item.quantity} * rate={item.rate_inr} = {expected_amt}, "
                f"reported={item.amount_inr}"
            ),
            document_id=item.document_id,
            source_evidence_id=item.evidence_id,
        )
        if abs(expected_amt - (item.amount_inr or 0.0)) > 1.0:
            mismatches.append(citation)
        else:
            verified_evidence.append(citation)
    if mismatches:
        return FindingCandidate(
            check_id="CHK-26",
            check_name="BOQ Arithmetic Verification",
            status="FAIL",
            severity="Major",
            observation=f"Found {len(mismatches)} BOQ arithmetic mismatch(es) where quantity × rate != amount.",
            expected_requirement="BOQ item amount must equal quantity × rate.",
            observed_value=(
                f"{len(mismatches)} mismatch(es), {len(incomplete)} incomplete item(s)"
            ),
            expected_value="0 arithmetic mismatches",
            method="Rule-based",
            confidence=0.99,
            recommended_action="Correct BOQ rate/quantity/amount formulas and re-verify estimate totals.",
            requires_engineer_review=True,
            assumptions=boq_assumptions,
            limitations=boq_limitations,
            evidence=mismatches,
        )
    if incomplete:
        incomplete_evidence = [
            EvidenceCitation(
                file_name=doc_map[item.document_id].filename
                if item.document_id in doc_map
                else str(item.document_id),
                page=str(item.source_page) if item.source_page else None,
                section_or_drawing=item.item_code or item.description[:60],
                quote_or_data=(
                    f"quantity={item.quantity}, rate={item.rate_inr}, amount={item.amount_inr}"
                ),
                document_id=item.document_id,
                source_evidence_id=item.evidence_id,
            )
            for item in incomplete
        ]
        return FindingCandidate(
            check_id="CHK-26",
            check_name="BOQ Arithmetic Verification",
            status="REVIEW",
            severity="Minor",
            observation=(
                f"Verified {len(verifiable)} BOQ item(s), but {len(incomplete)} item(s) "
                "are missing a rate or amount and cannot be checked."
            ),
            expected_requirement="Each published BOQ item should include quantity, rate, and amount.",
            observed_value=f"{len(verifiable)} verifiable, {len(incomplete)} incomplete",
            expected_value="All published items complete and arithmetically consistent",
            method="Rule-based",
            confidence=0.95,
            recommended_action="Review the cited BOQ rows and publish the missing rate or amount values.",
            requires_engineer_review=True,
            assumptions=boq_assumptions,
            limitations=boq_limitations,
            evidence=verified_evidence + incomplete_evidence,
        )
    return FindingCandidate(
        check_id="CHK-26",
        check_name="BOQ Arithmetic Verification",
        status="PASS",
        severity="Informational",
        observation=f"All {len(verifiable)} verifiable BOQ items pass quantity × rate == amount.",
        expected_requirement="quantity * rate_inr == amount_inr",
        observed_value=f"{len(verifiable)} verified",
        expected_value=f"{len(verifiable)} matching",
        method="Rule-based",
        confidence=0.99,
        recommended_action="No action required.",
        requires_engineer_review=False,
        assumptions=boq_assumptions,
        limitations=boq_limitations,
        evidence=verified_evidence,
    )


def _check_cross_doc_consistency(
    pavement_records: list[PavementRecord],
    chainage_sections: list[ChainageSection],
    doc_map: dict[uuid.UUID, Document],
) -> list[FindingCandidate]:
    findings: list[FindingCandidate] = []
    chainage_assumptions = [
        "Compares min(start)…max(end) chainage span per document after publish.",
    ]
    chainage_limitations = [
        "Does not validate intermediate chainage gaps or alignment continuity.",
    ]

    # CHK-31: Schedule-Drawing chainage range comparison across documents
    by_doc_ch: dict[uuid.UUID, list[ChainageSection]] = defaultdict(list)
    for c in chainage_sections:
        by_doc_ch[c.document_id].append(c)

    if len(by_doc_ch) >= 2:
        spans = {
            doc_id: (min(s.start_chainage_m for s in secs), max(s.end_chainage_m for s in secs))
            for doc_id, secs in by_doc_ch.items()
        }
        unique_spans = set(spans.values())
        ev = [
            EvidenceCitation(
                file_name=doc_map[d_id].filename if d_id in doc_map else str(d_id),
                page=None,
                section_or_drawing="Chainage Range",
                quote_or_data=f"{rng[0]} m to {rng[1]} m",
                document_id=d_id,
            )
            for d_id, rng in spans.items()
        ]
        if len(unique_spans) > 1:
            findings.append(
                FindingCandidate(
                    check_id="CHK-31",
                    check_name="Schedule–Drawing Consistency",
                    status="FAIL",
                    severity="Major",
                    observation="Project chainage extents differ across published DPR documents.",
                    expected_requirement="Start and end chainages must match across schedules and drawings.",
                    observed_value="; ".join(f"{r[0]}–{r[1]} m" for r in unique_spans),
                    expected_value="Consistent chainage span across all documents",
                    method="Cross-document comparison",
                    confidence=0.95,
                    recommended_action="Reconcile chainage boundaries between schedules and Plan & Profile.",
                    requires_engineer_review=True,
                    assumptions=chainage_assumptions,
                    limitations=chainage_limitations,
                    evidence=ev,
                )
            )
        else:
            only_span = next(iter(unique_spans))
            findings.append(
                FindingCandidate(
                    check_id="CHK-31",
                    check_name="Schedule–Drawing Consistency",
                    status="PASS",
                    severity="Informational",
                    observation=f"Chainage span ({only_span[0]}–{only_span[1]} m) is consistent across {len(spans)} documents.",
                    expected_requirement="Consistent chainage span across schedules and drawings.",
                    observed_value=f"{only_span[0]}–{only_span[1]} m",
                    expected_value=f"{only_span[0]}–{only_span[1]} m",
                    method="Cross-document comparison",
                    confidence=0.95,
                    recommended_action="No action required.",
                    requires_engineer_review=False,
                    assumptions=chainage_assumptions,
                    limitations=chainage_limitations,
                    evidence=ev,
                )
            )
    else:
        findings.append(
            FindingCandidate(
                check_id="CHK-31",
                check_name="Schedule–Drawing Consistency",
                status="NOT VERIFIABLE",
                severity="Informational",
                observation=(
                    "Need published chainage from at least two documents to compare schedule/drawing extents."
                    if chainage_sections
                    else "No published chainage sections are available for cross-document comparison."
                ),
                expected_requirement="Consistent chainage span across schedules and drawings.",
                observed_value=f"{len(by_doc_ch)} document(s) with chainage",
                expected_value="At least 2 documents with published chainage",
                method="Cross-document comparison",
                confidence=0.95,
                recommended_action="Approve and publish chainage from Schedule A/B and drawings, then re-run.",
                requires_engineer_review=True,
                assumptions=chainage_assumptions,
                limitations=chainage_limitations,
            )
        )

    # CHK-38: Internal consistency for same pavement layer across multiple documents
    by_layer: dict[str, list[PavementRecord]] = defaultdict(list)
    for p in pavement_records:
        by_layer[p.layer_name].append(p)

    consistency_assumptions = [
        "Compares normalized published layer thickness values with the same layer_name.",
    ]
    consistency_limitations = [
        "Different chainage stretches with intentional thickness variation are not modeled yet.",
    ]

    if not pavement_records:
        findings.append(
            FindingCandidate(
                check_id="CHK-38",
                check_name="DPR Internal Consistency",
                status="NOT VERIFIABLE",
                severity="Informational",
                observation="No published pavement layers available to check internal consistency.",
                expected_requirement="Consistent layer thickness across all DPR documents.",
                observed_value="0 pavement records",
                expected_value="Published pavement layers from one or more documents",
                method="Cross-document comparison",
                confidence=0.95,
                recommended_action="Publish pavement design records before re-running consistency checks.",
                requires_engineer_review=True,
                assumptions=consistency_assumptions,
                limitations=consistency_limitations,
            )
        )
        return findings

    for layer, recs in sorted(by_layer.items()):
        check_id = f"CHK-38-{layer}"
        vals = {r.value for r in recs}
        doc_ids = {r.document_id for r in recs}
        ev = [
            EvidenceCitation(
                file_name=doc_map[r.document_id].filename if r.document_id in doc_map else str(r.document_id),
                page=str(r.source_page) if r.source_page else None,
                section_or_drawing=layer,
                quote_or_data=f"{layer} = {r.value} {r.unit} (raw: {r.original_value})",
                document_id=r.document_id,
                source_evidence_id=r.evidence_id,
            )
            for r in recs
        ]
        if len(vals) > 1:
            findings.append(
                FindingCandidate(
                    check_id=check_id,
                    check_name=f"DPR Internal Consistency — {layer}",
                    status="FAIL",
                    severity="Major",
                    observation=f"Conflicting values for {layer} across DPR documents: {sorted(vals)} mm.",
                    expected_requirement=f"Consistent {layer} thickness across all DPR documents.",
                    observed_value=", ".join(f"{v} mm" for v in sorted(vals)),
                    expected_value="Single consistent value",
                    method="Cross-document comparison",
                    confidence=0.98,
                    recommended_action=f"Resolve discrepancy for {layer} thickness between cited documents.",
                    requires_engineer_review=True,
                    assumptions=consistency_assumptions,
                    limitations=consistency_limitations,
                    evidence=ev,
                )
            )
        elif len(doc_ids) >= 2:
            only_val = next(iter(vals))
            findings.append(
                FindingCandidate(
                    check_id=check_id,
                    check_name=f"DPR Internal Consistency — {layer}",
                    status="PASS",
                    severity="Informational",
                    observation=f"{layer} is consistent at {only_val} mm across {len(doc_ids)} documents.",
                    expected_requirement=f"Consistent {layer} thickness across all DPR documents.",
                    observed_value=f"{only_val} mm",
                    expected_value=f"{only_val} mm",
                    method="Cross-document comparison",
                    confidence=0.98,
                    recommended_action="No action required.",
                    requires_engineer_review=False,
                    assumptions=consistency_assumptions,
                    limitations=consistency_limitations,
                    evidence=ev,
                )
            )
        else:
            only_val = next(iter(vals))
            findings.append(
                FindingCandidate(
                    check_id=check_id,
                    check_name=f"DPR Internal Consistency — {layer}",
                    status="NOT VERIFIABLE",
                    severity="Informational",
                    observation=(
                        f"{layer} appears only in one published document ({only_val} mm); "
                        "cross-document consistency cannot be confirmed."
                    ),
                    expected_requirement=f"Consistent {layer} thickness across multiple DPR documents.",
                    observed_value=f"{only_val} mm in 1 document",
                    expected_value="Same value in 2+ documents",
                    method="Cross-document comparison",
                    confidence=0.95,
                    recommended_action=f"Publish {layer} from an additional DPR source if available, or accept single-source design.",
                    requires_engineer_review=True,
                    assumptions=consistency_assumptions,
                    limitations=consistency_limitations,
                    evidence=ev,
                )
            )

    return findings


def run_verification_for_submission(
    db: Session, submission: Submission
) -> VerificationRunSummary:
    """Run all deterministic & cross-document checks over verified engineering data."""
    docs = list(db.scalars(select(Document).where(Document.submission_id == submission.id)))
    doc_map = {d.id: d for d in docs}

    pavement_records = list(
        db.scalars(select(PavementRecord).where(PavementRecord.submission_id == submission.id))
    )
    chainage_sections = list(
        db.scalars(select(ChainageSection).where(ChainageSection.submission_id == submission.id))
    )
    boq_items = list(
        db.scalars(select(BoqItem).where(BoqItem.submission_id == submission.id))
    )

    published_data_available = bool(pavement_records or chainage_sections or boq_items)

    candidates: list[FindingCandidate] = [
        _check_completeness(docs),
        _check_document_quality(db, docs),
        *_check_pavement_thickness(pavement_records, doc_map),
        _check_boq_arithmetic(boq_items, doc_map),
        *_check_cross_doc_consistency(pavement_records, chainage_sections, doc_map),
    ]
    candidates = _sort_candidates(candidates)

    # Replace previous verification results for this submission cleanly
    db.execute(
        delete(VerificationResult).where(VerificationResult.submission_id == submission.id)
    )
    db.flush()

    persisted: list[VerificationResult] = []
    for c in candidates:
        vr = VerificationResult(
            project_id=submission.project_id,
            submission_id=submission.id,
            check_id=c.check_id,
            check_name=c.check_name,
            status=c.status,
            severity=c.severity,
            observation=c.observation,
            expected_requirement=c.expected_requirement,
            observed_value=c.observed_value,
            expected_value=c.expected_value,
            method=c.method,
            confidence=c.confidence,
            assumptions=c.assumptions,
            limitations=c.limitations,
            recommended_action=c.recommended_action,
            requires_engineer_review=c.requires_engineer_review,
        )
        db.add(vr)
        db.flush()
        for ev in c.evidence:
            db.add(
                VerificationEvidence(
                    result_id=vr.id,
                    document_id=ev.document_id,
                    source_evidence_id=ev.source_evidence_id,
                    file_name=ev.file_name,
                    page=ev.page,
                    section_or_drawing=ev.section_or_drawing,
                    quote_or_data=ev.quote_or_data,
                )
            )
        persisted.append(vr)

    db.commit()
    for vr in persisted:
        db.refresh(vr)
    return VerificationRunSummary(
        results=persisted,
        document_count=len(docs),
        pavement_record_count=len(pavement_records),
        chainage_section_count=len(chainage_sections),
        boq_item_count=len(boq_items),
        published_data_available=published_data_available,
        submission_status=submission.status,
    )
