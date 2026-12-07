import io
from pathlib import Path
import uuid

from fastapi.testclient import TestClient
import openpyxl
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.database.session import Base, get_db
from app.ingestion.normalization.chainage import parse_chainage
from app.ingestion.normalization.units import normalize_measurement
from app.ingestion.normalization.validators import ChainageCandidate, PavementCandidate
from app.ingestion.publishing.publisher import publish_approved_submission
from app.main import app as fastapi_app
from app.models.core import Document, Project, Submission
from app.models.engineering import BoqItem, ChainageSection, PavementRecord
from app.models.staging import ExtractionJob, ExtractedFact, SourceEvidence
from app.storage.local import LocalStorageBackend, get_storage_backend
from app.verification.engine import _check_boq_arithmetic


def test_unit_and_chainage_normalization() -> None:
    m_to_mm = normalize_measurement(0.04, "m", category="length_mm", original_value="0.04 m")
    assert m_to_mm.normalized_value == 40.0
    assert m_to_mm.normalized_unit == "mm"

    mm_word = normalize_measurement(40, "millimetres", category="length_mm")
    assert mm_word.normalized_value == 40.0
    assert mm_word.normalized_unit == "mm"

    ch = parse_chainage("118+745", alignment_reference="EXISTING")
    assert ch.original == "118+745"
    assert ch.chainage_m == 118745
    assert ch.alignment_reference == "EXISTING"


def test_validators_enforce_relationships_and_domains() -> None:
    with pytest.raises(ValueError, match="exceeds end chainage"):
        ChainageCandidate(
            project_id=uuid.uuid4(),
            submission_id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            source_fact_id=uuid.uuid4(),
            evidence_id=uuid.uuid4(),
            start_chainage_original="120+000",
            start_chainage_m=120000,
            end_chainage_original="118+745",
            end_chainage_m=118745,
            alignment_reference="PROPOSED",
        )

    with pytest.raises(ValueError, match="Unrecognized pavement layer"):
        PavementCandidate(
            project_id=uuid.uuid4(),
            submission_id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            source_fact_id=uuid.uuid4(),
            evidence_id=uuid.uuid4(),
            layer_name="UNKNOWN_LAYER",
            value=40.0,
            unit="mm",
            original_value="40 mm",
        )


def test_controlled_transactional_publish_and_idempotency(tmp_path: Path) -> None:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={"schema_translate_map": {"core": None, "staging": None, "engineering": None, "knowledge": None, "verification": None}},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    storage = LocalStorageBackend(tmp_path)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    fastapi_app.dependency_overrides[get_db] = override_get_db
    fastapi_app.dependency_overrides[get_storage_backend] = lambda: storage

    try:
        client = TestClient(fastapi_app)
        prj = client.post("/api/projects", json={"project_code": "PRJ_0001", "name": "NH-753B"}).json()
        sub = client.post(
            "/api/submissions",
            json={"project_id": prj["id"], "submission_code": "SUB_0001", "submission_revision": "R1"},
        ).json()

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Pavement"
        ws.append(["Layer", "Thickness"])
        ws.append(["Bituminous Concrete", "0.04 m"])
        ws.append(["DBM", "999 mm"])
        buf = io.BytesIO()
        wb.save(buf)
        wb.close()

        up = client.post(
            "/api/documents/upload",
            data={"submission_id": sub["id"]},
            files=[("files", ("NH 753B - Pavement Design Report.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))],
        ).json()
        doc_id = up["documents"][0]["id"]
        assert client.post(f"/api/extraction/{doc_id}/start").json()["status"] == "COMPLETED"

        pending = client.get(f"/api/reviews/pending?document_id={doc_id}&target_type=FACT").json()
        f_004 = next(f for f in pending if f["raw_payload"]["numeric_value"] == 0.04)
        f_999 = next(f for f in pending if f["raw_payload"]["numeric_value"] == 999.0)

        # Approve 0.04 m, reject 999 mm
        assert client.post(f"/api/reviews/FACT/{f_004['item_id']}/approve", json={"reviewer_id": "rev1"}).status_code == 200
        assert client.post(f"/api/reviews/FACT/{f_999['item_id']}/reject", json={"reviewer_id": "rev1"}).status_code == 200

        # Add an approved chainage fact directly in staging to verify chainage publication
        db = TestingSessionLocal()
        ev = db.scalar(select(SourceEvidence).where(SourceEvidence.document_id == uuid.UUID(doc_id)).limit(1))
        ch_fact = ExtractedFact(
            document_id=uuid.UUID(doc_id),
            extraction_job_id=ev.extraction_job_id,
            evidence_id=ev.id,
            fact_type="CHAINAGE_SECTION",
            parameter_name="chainage",
            raw_value="118+745",
            context={"end_chainage": "120+000", "alignment_reference": "EXISTING"},
            extraction_method="MANUAL_TEST",
            confidence=1.0,
            review_status="APPROVED",
        )
        db.add(ch_fact)
        db.commit()
        db.close()

        # Publish once
        pub1 = client.post(f"/api/submissions/{sub['id']}/publish").json()
        assert pub1["published_pavement"] == 1
        assert pub1["published_chainage"] == 1
        assert pub1["validation_errors"] == []

        # Verify normalized values in production engineering tables
        db = TestingSessionLocal()
        pavs = list(db.scalars(select(PavementRecord)))
        assert len(pavs) == 1
        assert pavs[0].value == 40.0
        assert pavs[0].unit == "mm"
        assert pavs[0].original_value == "0.04 m"

        chs = list(db.scalars(select(ChainageSection)))
        assert len(chs) == 1
        assert chs[0].start_chainage_m == 118745
        assert chs[0].end_chainage_m == 120000
        assert chs[0].alignment_reference == "EXISTING"
        db.close()

        # Re-running publish must be idempotent (no duplicate production rows)
        pub2 = client.post(f"/api/submissions/{sub['id']}/publish").json()
        assert pub2["published_pavement"] == 0
        assert pub2["published_chainage"] == 0
    finally:
        fastapi_app.dependency_overrides.clear()


def test_boq_publishing_groups_numeric_cells_by_source_row() -> None:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={
            "schema_translate_map": {
                "core": None,
                "staging": None,
                "engineering": None,
                "knowledge": None,
                "verification": None,
            }
        },
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()
    try:
        project = Project(project_code="BOQ_TEST", name="BOQ test project")
        db.add(project)
        db.flush()
        submission = Submission(
            project_id=project.id,
            submission_code="SUB_0001",
            submission_revision="R1",
        )
        db.add(submission)
        db.flush()
        document = Document(
            project_id=project.id,
            submission_id=submission.id,
            document_code="DOC_001",
            filename="Cost Estimate.xlsx",
            document_type="BOQ_ESTIMATE",
            file_hash="a" * 64,
            file_size=1024,
            extension="xlsx",
            mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            storage_path="boq-test.xlsx",
            status="EXTRACTED",
        )
        db.add(document)
        db.flush()
        job = ExtractionJob(
            document_id=document.id,
            submission_id=submission.id,
            status="COMPLETED",
        )
        db.add(job)
        db.flush()

        for column_index, header, raw_value, numeric_value in (
            (2, "Quantity", "3.5", 3.5),
            (3, "Rate (INR)", "100", 100.0),
            (4, "Amount (INR)", "350", 350.0),
        ):
            evidence = SourceEvidence(
                document_id=document.id,
                extraction_job_id=job.id,
                sheet_name="BOQ",
                table_number=1,
                row_index=2,
                column_index=column_index,
                cell_ref=f"{chr(64 + column_index)}2",
                raw_text=raw_value,
                extraction_method="EXCEL_OPENPYXL",
                confidence=0.99,
            )
            db.add(evidence)
            db.flush()
            db.add(
                ExtractedFact(
                    document_id=document.id,
                    extraction_job_id=job.id,
                    evidence_id=evidence.id,
                    fact_type="EXCEL_CELL",
                    parameter_name=header,
                    raw_value=raw_value,
                    numeric_value=numeric_value,
                    context={"sheet": "BOQ", "header": header, "row_label": "Earthwork"},
                    extraction_method="EXCEL_OPENPYXL",
                    confidence=0.99,
                    review_status="APPROVED",
                )
            )
        evidence = SourceEvidence(
            document_id=document.id,
            extraction_job_id=job.id,
            sheet_name="BOQ",
            table_number=1,
            row_index=3,
            column_index=2,
            cell_ref="B3",
            raw_text="2",
            extraction_method="EXCEL_OPENPYXL",
            confidence=0.99,
        )
        db.add(evidence)
        db.flush()
        db.add(
            ExtractedFact(
                document_id=document.id,
                extraction_job_id=job.id,
                evidence_id=evidence.id,
                fact_type="EXCEL_CELL",
                parameter_name="Quantity",
                raw_value="2",
                numeric_value=2.0,
                context={"sheet": "BOQ", "header": "Quantity", "row_label": "Concrete"},
                extraction_method="EXCEL_OPENPYXL",
                confidence=0.99,
                review_status="APPROVED",
            )
        )
        db.commit()

        result = publish_approved_submission(db, submission)
        items = list(db.scalars(select(BoqItem)))

        assert result.published_boq == 2
        assert len(items) == 2
        earthwork = next(item for item in items if item.description == "Earthwork")
        assert earthwork.quantity == 3.5
        assert earthwork.rate_inr == 100.0
        assert earthwork.amount_inr == 350.0
        incomplete = next(item for item in items if item.description == "Concrete")
        assert incomplete.quantity == 2.0
        assert incomplete.rate_inr is None
        assert incomplete.amount_inr is None

        finding = _check_boq_arithmetic(items, {document.id: document})
        assert finding.status == "REVIEW"
        assert finding.observed_value == "1 verifiable, 1 incomplete"
        verified_finding = _check_boq_arithmetic([earthwork], {document.id: document})
        assert verified_finding.status == "PASS"
        assert len(verified_finding.evidence) == 1
    finally:
        db.close()
        engine.dispose()
