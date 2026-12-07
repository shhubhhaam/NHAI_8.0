from dataclasses import dataclass, field
import hashlib
import re
import uuid

from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.ingestion.normalization.chainage import parse_chainage
from app.ingestion.normalization.units import normalize_measurement
from app.ingestion.normalization.validators import (
    ChainageCandidate,
    PavementCandidate,
    SpatialCandidate,
    TrafficCandidate,
)
from app.models.core import Document, Submission
from app.models.engineering import (
    BoqItem,
    ChainageSection,
    PavementRecord,
    SpatialFeature,
    TrafficRecord,
)
from app.models.staging import ExtractedFact, ExtractedGeometry, SourceEvidence


@dataclass
class PublishResult:
    submission_id: uuid.UUID
    publication_version: int
    published_pavement: int = 0
    published_traffic: int = 0
    published_chainage: int = 0
    published_boq: int = 0
    published_spatial: int = 0
    already_published_skipped: int = 0
    validation_errors: list[dict] = field(default_factory=list)


def _effective_fact_values(fact: ExtractedFact) -> tuple[float | None, str | None, str]:
    """Return (numeric_value, unit, raw_value) preferring human-corrected payload over raw."""
    corr = fact.corrected_payload or {}
    num_val = corr.get("numeric_value", fact.numeric_value)
    unit = corr.get("unit", fact.unit)
    raw_val = str(corr.get("raw_value", fact.raw_value))
    return num_val, unit, raw_val


def _infer_layer_from_fact(fact: ExtractedFact, ev: SourceEvidence | None) -> str | None:
    ctx = fact.context or {}
    for candidate in (ctx.get("layer_name"), ctx.get("row_label"), fact.parameter_name):
        if isinstance(candidate, str) and candidate.strip():
            return candidate
    if ev and ev.raw_text:
        return ev.raw_text
    return None


def _idempotency_exists(db: Session, model_cls: type, key: str) -> bool:
    return (
        db.scalar(select(model_cls.id).where(model_cls.idempotency_key == key).limit(1))
        is not None
    )


def _boq_field_kind(fact: ExtractedFact, evidence: SourceEvidence | None) -> str | None:
    context = fact.context or {}
    header = context.get("header")
    if not isinstance(header, str):
        headers = context.get("headers")
        column_index = evidence.column_index if evidence else None
        if (
            isinstance(headers, list)
            and column_index is not None
            and 0 < column_index <= len(headers)
        ):
            header = headers[column_index - 1]
    if not isinstance(header, str):
        header = fact.parameter_name

    normalized = re.sub(r"[^a-z]+", " ", header.lower()).strip()
    if re.search(r"\b(quantity|qty)\b", normalized):
        return "quantity"
    if re.search(r"\b(rate|price)\b", normalized):
        return "rate"
    if re.search(r"\b(amount|extension)\b", normalized):
        return "amount"
    return None


def _boq_row_key(
    fact: ExtractedFact, evidence: SourceEvidence | None
) -> tuple[object, ...]:
    context = fact.context or {}
    if evidence is not None and evidence.row_index is not None:
        return (
            fact.document_id,
            fact.extraction_job_id,
            evidence.sheet_name or context.get("sheet"),
            evidence.table_number,
            evidence.page_number,
            evidence.row_index,
        )
    return (fact.document_id, fact.extraction_job_id, fact.id)


def publish_approved_submission(
    db: Session,
    submission: Submission,
    publication_version: int = 1,
) -> PublishResult:
    """Transactionally and idempotently publish APPROVED staging records to engineering tables."""
    result = PublishResult(submission_id=submission.id, publication_version=publication_version)

    docs = list(db.scalars(select(Document).where(Document.submission_id == submission.id)))
    doc_map = {d.id: d for d in docs}
    if not doc_map:
        return result

    approved_facts = list(
        db.scalars(
            select(ExtractedFact).where(
                ExtractedFact.document_id.in_(doc_map.keys()),
                ExtractedFact.review_status == "APPROVED",
            )
        )
    )
    evidence_ids = {fact.evidence_id for fact in approved_facts}
    evidence_map = (
        {
            evidence.id: evidence
            for evidence in db.scalars(
                select(SourceEvidence).where(SourceEvidence.id.in_(evidence_ids))
            )
        }
        if evidence_ids
        else {}
    )
    approved_geoms = list(
        db.scalars(
            select(ExtractedGeometry).where(
                ExtractedGeometry.document_id.in_(doc_map.keys()),
                ExtractedGeometry.review_status == "APPROVED",
            )
        )
    )

    try:
        for fact in approved_facts:
            doc = doc_map[fact.document_id]
            ev = evidence_map.get(fact.evidence_id)
            source_page = ev.page_number if ev else None
            idem_key = f"{submission.id}:{fact.id}:v{publication_version}"
            num_val, unit, raw_val = _effective_fact_values(fact)

            # 1. Chainage facts
            if fact.parameter_name.lower() == "chainage" or "CHAINAGE" in fact.fact_type.upper():
                if _idempotency_exists(db, ChainageSection, idem_key):
                    result.already_published_skipped += 1
                    continue
                try:
                    ctx = fact.context or {}
                    align_ref = str(ctx.get("alignment_reference", "PROPOSED"))
                    start_ch = parse_chainage(raw_val, alignment_reference=align_ref)
                    end_raw = str(ctx.get("end_chainage", raw_val))
                    end_ch = parse_chainage(end_raw, alignment_reference=align_ref)
                    cand = ChainageCandidate(
                        project_id=submission.project_id,
                        submission_id=submission.id,
                        document_id=doc.id,
                        source_fact_id=fact.id,
                        evidence_id=fact.evidence_id,
                        start_chainage_original=start_ch.original,
                        start_chainage_m=start_ch.chainage_m,
                        end_chainage_original=end_ch.original,
                        end_chainage_m=end_ch.chainage_m,
                        alignment_reference=start_ch.alignment_reference,
                        source_page=source_page,
                    )
                    db.add(
                        ChainageSection(
                            **cand.model_dump(),
                            publication_version=publication_version,
                            idempotency_key=idem_key,
                        )
                    )
                    fact.review_status = "PUBLISHED"
                    result.published_chainage += 1
                except (ValueError, ValidationError) as exc:
                    result.validation_errors.append({"fact_id": str(fact.id), "error": str(exc)})
                continue

            # 2. Pavement thickness facts
            if doc.document_type in {"PAVEMENT_REPORT", "TYPICAL_CROSS_SECTION"} or (
                fact.parameter_name.lower() in {"thickness", "layer_thickness"}
            ):
                if _idempotency_exists(db, PavementRecord, idem_key):
                    result.already_published_skipped += 1
                    continue
                if num_val is None:
                    result.validation_errors.append({"fact_id": str(fact.id), "error": "Missing numeric value"})
                    continue
                try:
                    norm = normalize_measurement(num_val, unit, category="length_mm", original_value=raw_val)
                    layer_raw = _infer_layer_from_fact(fact, ev) or "BITUMINOUS_CONCRETE"
                    cand = PavementCandidate(
                        project_id=submission.project_id,
                        submission_id=submission.id,
                        document_id=doc.id,
                        source_fact_id=fact.id,
                        evidence_id=fact.evidence_id,
                        layer_name=layer_raw,
                        value=norm.normalized_value,
                        unit=norm.normalized_unit,
                        original_value=norm.original_value,
                        source_page=source_page,
                    )
                    db.add(
                        PavementRecord(
                            **cand.model_dump(),
                            publication_version=publication_version,
                            idempotency_key=idem_key,
                        )
                    )
                    fact.review_status = "PUBLISHED"
                    result.published_pavement += 1
                except (ValueError, ValidationError) as exc:
                    result.validation_errors.append({"fact_id": str(fact.id), "error": str(exc)})
                continue

            # 3. Traffic facts
            if doc.document_type == "TRAFFIC_REPORT":
                if _idempotency_exists(db, TrafficRecord, idem_key):
                    result.already_published_skipped += 1
                    continue
                if num_val is None:
                    result.validation_errors.append({"fact_id": str(fact.id), "error": "Missing numeric value"})
                    continue
                try:
                    norm = normalize_measurement(num_val, unit, category="traffic", original_value=raw_val)
                    ctx = fact.context or {}
                    veh = str(ctx.get("vehicle_category", fact.parameter_name))
                    cand = TrafficCandidate(
                        project_id=submission.project_id,
                        submission_id=submission.id,
                        document_id=doc.id,
                        source_fact_id=fact.id,
                        evidence_id=fact.evidence_id,
                        vehicle_category=veh,
                        traffic_volume=norm.normalized_value,
                        unit=norm.normalized_unit,
                        original_value=norm.original_value,
                        source_page=source_page,
                    )
                    db.add(
                        TrafficRecord(
                            **cand.model_dump(),
                            publication_version=publication_version,
                            idempotency_key=idem_key,
                        )
                    )
                    fact.review_status = "PUBLISHED"
                    result.published_traffic += 1
                except (ValueError, ValidationError) as exc:
                    result.validation_errors.append({"fact_id": str(fact.id), "error": str(exc)})
                continue

            if doc.document_type == "BOQ_ESTIMATE":
                continue

        boq_rows: dict[tuple[object, ...], list[tuple[ExtractedFact, SourceEvidence | None]]] = {}
        for fact in approved_facts:
            if doc_map[fact.document_id].document_type != "BOQ_ESTIMATE":
                continue
            ev = evidence_map.get(fact.evidence_id)
            boq_rows.setdefault(_boq_row_key(fact, ev), []).append((fact, ev))

        for row_key, row_facts in boq_rows.items():
            fields: dict[str, list[tuple[ExtractedFact, SourceEvidence | None]]] = {}
            for fact, ev in row_facts:
                field_kind = _boq_field_kind(fact, ev)
                if field_kind:
                    fields.setdefault(field_kind, []).append((fact, ev))

            if not fields:
                continue

            duplicate_fields = [name for name, candidates in fields.items() if len(candidates) > 1]
            if duplicate_fields:
                result.validation_errors.append(
                    {
                        "document_id": str(row_facts[0][0].document_id),
                        "row": str(row_key[-1]),
                        "error": f"Multiple numeric values found for BOQ field(s): {', '.join(duplicate_fields)}",
                    }
                )
                continue

            quantity_entry = fields.get("quantity", [None])[0]
            if quantity_entry is None:
                result.validation_errors.append(
                    {
                        "document_id": str(row_facts[0][0].document_id),
                        "row": str(row_key[-1]),
                        "error": "BOQ row has rate or amount values but no recognized quantity.",
                    }
                )
                continue

            quantity_fact, quantity_evidence = quantity_entry
            quantity_value, quantity_unit, _ = _effective_fact_values(quantity_fact)
            if quantity_value is None:
                result.validation_errors.append(
                    {"fact_id": str(quantity_fact.id), "error": "Missing numeric quantity"}
                )
                continue

            try:
                quantity = float(quantity_value)
                rate_entry = fields.get("rate", [None])[0]
                amount_entry = fields.get("amount", [None])[0]
                rate = (
                    float(_effective_fact_values(rate_entry[0])[0])
                    if rate_entry and _effective_fact_values(rate_entry[0])[0] is not None
                    else None
                )
                amount = (
                    float(_effective_fact_values(amount_entry[0])[0])
                    if amount_entry and _effective_fact_values(amount_entry[0])[0] is not None
                    else None
                )
            except (TypeError, ValueError) as exc:
                result.validation_errors.append(
                    {"fact_id": str(quantity_fact.id), "error": f"Invalid BOQ numeric value: {exc}"}
                )
                continue

            row_context = quantity_fact.context or {}
            description = row_context.get("row_label")
            if not isinstance(description, str) or not description.strip():
                description = quantity_fact.parameter_name
            description = description.strip()
            source_fact, source_evidence = amount_entry or rate_entry or quantity_entry
            source_page = source_evidence.page_number if source_evidence else None
            row_identity = "|".join(str(part) for part in (*row_key, publication_version))
            row_idempotency_key = hashlib.sha256(row_identity.encode("utf-8")).hexdigest()

            if _idempotency_exists(db, BoqItem, row_idempotency_key):
                result.already_published_skipped += 1
                continue

            db.add(
                BoqItem(
                    project_id=submission.project_id,
                    submission_id=submission.id,
                    document_id=quantity_fact.document_id,
                    source_fact_id=quantity_fact.id,
                    evidence_id=source_fact.evidence_id,
                    description=description,
                    quantity=quantity,
                    unit=(quantity_unit or "unit"),
                    rate_inr=rate,
                    amount_inr=amount,
                    source_page=source_page,
                    publication_version=publication_version,
                    idempotency_key=row_idempotency_key,
                )
            )
            for fact, _ in row_facts:
                if _boq_field_kind(fact, evidence_map.get(fact.evidence_id)):
                    fact.review_status = "PUBLISHED"
            result.published_boq += 1

        # 5. Approved spatial geometries -> engineering.spatial_features (+ PostGIS geom when available)
        for geom in approved_geoms:
            idem_key = f"{submission.id}:{geom.id}:v{publication_version}"
            if _idempotency_exists(db, SpatialFeature, idem_key):
                result.already_published_skipped += 1
                continue
            if not geom.wkt:
                continue
            try:
                cand = SpatialCandidate(
                    project_id=submission.project_id,
                    submission_id=submission.id,
                    document_id=geom.document_id,
                    source_geometry_id=geom.id,
                    evidence_id=geom.evidence_id,
                    feature_name=geom.feature_name,
                    geometry_type=geom.geometry_type,
                    wkt=geom.wkt,
                    srid=geom.srid,
                    properties=geom.properties,
                )
                sf = SpatialFeature(
                    **cand.model_dump(),
                    publication_version=publication_version,
                    idempotency_key=idem_key,
                )
                db.add(sf)
                db.flush()

                # Populate PostGIS geom column on PostgreSQL
                if db.bind and db.bind.dialect.name == "postgresql":
                    db.execute(
                        text(
                            "UPDATE engineering.spatial_features "
                            "SET geom = ST_GeomFromText(:wkt, :srid) WHERE id = :id"
                        ),
                        {"wkt": sf.wkt, "srid": sf.srid, "id": sf.id},
                    )
                geom.review_status = "PUBLISHED"
                result.published_spatial += 1
            except (ValueError, ValidationError) as exc:
                result.validation_errors.append({"geometry_id": str(geom.id), "error": str(exc)})

        if (
            result.published_pavement
            + result.published_traffic
            + result.published_chainage
            + result.published_boq
            + result.published_spatial
        ) > 0:
            submission.status = "PUBLISHED"

        db.commit()
    except Exception:
        db.rollback()
        raise

    return result
