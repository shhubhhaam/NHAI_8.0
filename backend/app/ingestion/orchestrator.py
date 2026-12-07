from dataclasses import asdict
from datetime import datetime, timezone
import json
import logging
import uuid

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.ingestion.extractors.base import (
    CorruptedDocumentError,
    RawFact,
    RawGeometry,
    RawTable,
    RawTextBlock,
    RawWarning,
)
from app.ingestion.extractors.drawings import extract_drawing_vectors
from app.ingestion.extractors.excel import extract_excel
from app.ingestion.extractors.geospatial import extract_kmz_or_kml
from app.ingestion.extractors.ocr import extract_pdf_pages_ocr
from app.ingestion.extractors.pdf_tables import extract_pdf_tables
from app.ingestion.extractors.pdf_text import extract_pdf_text
from app.ingestion.extractors.powerpoint import extract_pptx
from app.ingestion.quality.checks import extract_table_candidate_facts, run_quality_checks
from app.models.core import Document, Project, Submission
from app.models.staging import (
    ExtractedFact,
    ExtractedGeometry,
    ExtractedTable,
    ExtractedTextBlock,
    ExtractionJob,
    ExtractionWarning,
    SourceEvidence,
)
from app.storage.base import StorageBackend

logger = logging.getLogger(__name__)


def run_extraction_for_document(
    db: Session,
    storage: StorageBackend,
    document: Document,
    job: ExtractionJob | None = None,
) -> ExtractionJob:
    """Execute Stage 1 extraction for a document and persist raw outputs to staging."""
    if job is None:
        job = ExtractionJob(
            document_id=document.id,
            submission_id=document.submission_id,
            status="RUNNING",
            extractor_version="phase3-v1",
            started_at=datetime.now(timezone.utc),
        )
    else:
        job.status = "RUNNING"
        job.started_at = datetime.now(timezone.utc)
        job.error_message = None
    document.status = "EXTRACTING"
    db.add(job)
    db.flush()
    db.commit()
    db.refresh(job)

    raw_bytes = storage.read(document.storage_path)
    ext = document.extension.lower().lstrip(".")

    text_blocks: list[RawTextBlock] = []
    tables: list[RawTable] = []
    facts: list[RawFact] = []
    geometries: list[RawGeometry] = []
    warnings: list[RawWarning] = []

    try:
        if ext == "pdf":
            pdf_blocks, pdf_warnings, _ = extract_pdf_text(raw_bytes)
            pdf_tables, tbl_warnings = extract_pdf_tables(raw_bytes)
            text_blocks.extend(pdf_blocks)
            tables.extend(pdf_tables)
            warnings.extend(pdf_warnings)
            warnings.extend(tbl_warnings)
            facts.extend(extract_table_candidate_facts(pdf_tables))

            # Run OCR selectively on pages that lacked usable digital text
            scanned_pages = [
                w.page_number
                for w in pdf_warnings
                if w.check_name == "EMPTY_OR_SCANNED_PAGE" and w.page_number is not None
            ]
            if scanned_pages:
                ocr_blocks, ocr_warnings = extract_pdf_pages_ocr(raw_bytes, scanned_pages)
                text_blocks.extend(ocr_blocks)
                warnings.extend(ocr_warnings)

            # Extract vector & chainage annotations for engineering drawings / TCS
            if document.document_type in {"ENGINEERING_DRAWING", "TYPICAL_CROSS_SECTION"}:
                vec_geoms, vec_facts, vec_warnings = extract_drawing_vectors(raw_bytes)
                geometries.extend(vec_geoms)
                facts.extend(vec_facts)
                warnings.extend(vec_warnings)
        elif ext in {"xlsx", "xlsm"}:
            xl_tables, xl_facts, xl_warnings = extract_excel(raw_bytes)
            tables.extend(xl_tables)
            facts.extend(xl_facts)
            warnings.extend(xl_warnings)
        elif ext == "pptx":
            ppt_blocks, ppt_tables, ppt_warnings = extract_pptx(raw_bytes)
            text_blocks.extend(ppt_blocks)
            tables.extend(ppt_tables)
            warnings.extend(ppt_warnings)
            facts.extend(extract_table_candidate_facts(ppt_tables))
        elif ext in {"kmz", "kml"}:
            kmz_geoms, kmz_warnings = extract_kmz_or_kml(raw_bytes, extension=ext)
            geometries.extend(kmz_geoms)
            warnings.extend(kmz_warnings)
        else:
            warnings.append(
                RawWarning(
                    check_name="ADAPTER_AVAILABILITY",
                    severity="INFO",
                    message=f"No extraction adapter configured for '.{ext}'.",
                    details={"extension": ext},
                )
            )
    except CorruptedDocumentError as exc:
        job.status = "FAILED"
        job.error_message = str(exc)
        job.completed_at = datetime.now(timezone.utc)
        document.status = "EXTRACTION_FAILED"
        db.add(
            ExtractionWarning(
                document_id=document.id,
                extraction_job_id=job.id,
                check_name="FILE_READABILITY",
                severity="ERROR",
                message=str(exc),
            )
        )
        db.commit()
        db.refresh(job)
        return job

    all_warnings = run_quality_checks(text_blocks, tables, facts, warnings, geometries=geometries)

    # Save immutable raw JSON artifact in storage
    project = db.get(Project, document.project_id)
    submission = db.get(Submission, document.submission_id)
    prj_code = project.project_code if project else str(document.project_id)
    sub_code = f"{submission.submission_code}_{submission.submission_revision}" if submission else str(document.submission_id)
    artifact_key = f"{prj_code}/{sub_code}/extractions/{document.id}_{job.id}.json"
    raw_snapshot = {
        "document_id": str(document.id),
        "extraction_job_id": str(job.id),
        "text_blocks": [asdict(b) for b in text_blocks],
        "tables": [asdict(t) for t in tables],
        "facts": [asdict(f) for f in facts],
        "geometries": [asdict(g) for g in geometries],
        "warnings": [asdict(w) for w in all_warnings],
    }
    job.raw_artifact_path = storage.save(
        artifact_key, json.dumps(raw_snapshot, ensure_ascii=False, indent=2).encode("utf-8")
    )

    # Persist text blocks + source evidence
    for blk in text_blocks:
        ev = SourceEvidence(
            id=uuid.uuid4(),
            document_id=document.id,
            extraction_job_id=job.id,
            page_number=blk.page_number,
            bounding_box=blk.bounding_box,
            raw_text=blk.text,
            extraction_method=blk.extraction_method,
            confidence=blk.confidence,
        )
        db.add(ev)
        db.add(
            ExtractedTextBlock(
                document_id=document.id,
                extraction_job_id=job.id,
                evidence=ev,
                page_number=blk.page_number,
                block_index=blk.block_index,
                section_heading=blk.section_heading,
                text=blk.text,
                bounding_box=blk.bounding_box,
                extraction_method=blk.extraction_method,
                confidence=blk.confidence,
            )
        )

    # Persist tables + source evidence
    for tbl in tables:
        ev = SourceEvidence(
            id=uuid.uuid4(),
            document_id=document.id,
            extraction_job_id=job.id,
            page_number=tbl.page_number,
            sheet_name=tbl.sheet_name,
            table_number=tbl.table_number,
            bounding_box=tbl.bounding_box,
            raw_text=json.dumps({"headers": tbl.headers, "rows": tbl.rows[:5]}, ensure_ascii=False),
            extraction_method=tbl.extraction_method,
            confidence=tbl.confidence,
        )
        db.add(ev)
        db.add(
            ExtractedTable(
                document_id=document.id,
                extraction_job_id=job.id,
                evidence=ev,
                page_number=tbl.page_number,
                sheet_name=tbl.sheet_name,
                table_number=tbl.table_number,
                headers=tbl.headers,
                rows=tbl.rows,
                row_count=len(tbl.rows),
                col_count=len(tbl.headers),
                extraction_method=tbl.extraction_method,
                confidence=tbl.confidence,
            )
        )

    # Persist candidate facts + source evidence
    for fct in facts:
        ev = SourceEvidence(
            id=uuid.uuid4(),
            document_id=document.id,
            extraction_job_id=job.id,
            page_number=fct.page_number,
            sheet_name=fct.sheet_name,
            table_number=fct.table_number,
            row_index=fct.row_index,
            column_index=fct.column_index,
            cell_ref=fct.cell_ref,
            bounding_box=fct.bounding_box,
            raw_text=fct.raw_value,
            extraction_method=fct.extraction_method,
            confidence=fct.confidence,
        )
        db.add(ev)
        db.add(
            ExtractedFact(
                document_id=document.id,
                extraction_job_id=job.id,
                evidence=ev,
                fact_type=fct.fact_type,
                parameter_name=fct.parameter_name,
                raw_value=fct.raw_value,
                numeric_value=fct.numeric_value,
                unit=fct.unit,
                context=fct.context,
                extraction_method=fct.extraction_method,
                confidence=fct.confidence,
            )
        )

    # Persist geometries + source evidence
    for geom in geometries:
        ev = SourceEvidence(
            id=uuid.uuid4(),
            document_id=document.id,
            extraction_job_id=job.id,
            page_number=geom.page_number,
            bounding_box=geom.bounding_box,
            raw_text=geom.wkt or geom.feature_name,
            extraction_method=geom.extraction_method,
            confidence=geom.confidence,
        )
        db.add(ev)
        db.add(
            ExtractedGeometry(
                document_id=document.id,
                extraction_job_id=job.id,
                evidence=ev,
                feature_name=geom.feature_name,
                geometry_type=geom.geometry_type,
                wkt=geom.wkt,
                srid=geom.srid,
                properties=geom.properties,
                extraction_method=geom.extraction_method,
                confidence=geom.confidence,
            )
        )

    # Persist quality warnings
    for wrn in all_warnings:
        db.add(
            ExtractionWarning(
                document_id=document.id,
                extraction_job_id=job.id,
                check_name=wrn.check_name,
                severity=wrn.severity,
                message=wrn.message,
                details=wrn.details,
            )
        )

    job.status = "COMPLETED"
    job.completed_at = datetime.now(timezone.utc)
    document.status = "EXTRACTED"
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        try:
            if job.raw_artifact_path and storage.exists(job.raw_artifact_path):
                storage.delete(job.raw_artifact_path)
        except OSError:
            logger.exception(
                "Failed extraction left an unreferenced raw artifact at %s",
                job.raw_artifact_path,
            )
        raise
    db.refresh(job)
    return job
