import io
from pathlib import Path
import uuid

from fastapi.testclient import TestClient
import openpyxl
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.database.session import Base, get_db
from app.main import app as fastapi_app
from app.models.staging import ExtractedFact, SourceEvidence
from app.storage.local import LocalStorageBackend, get_storage_backend


def test_phase8_end_to_end_verification_and_report(tmp_path: Path) -> None:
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
        prj = client.post("/api/projects", json={"project_code": "NH-753B", "name": "Netrang-Sagbara"}).json()
        sub = client.post(
            "/api/submissions",
            json={"project_id": prj["id"], "submission_code": "SUB_0001", "submission_revision": "R1"},
        ).json()

        # Upload Pavement Report (25 mm BC -> fails IRC:37 40 mm baseline) + Schedule A + Drawing
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Pavement"
        ws.append(["Layer", "Thickness"])
        ws.append(["Bituminous Concrete", "25 mm"])
        buf = io.BytesIO()
        wb.save(buf)
        wb.close()

        up = client.post(
            "/api/documents/upload",
            data={"submission_id": sub["id"]},
            files=[
                ("files", ("NH 753B - Pavement Design Report.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
                ("files", ("Schedule A (NH-753B).pdf", b"%PDF-1.4\n%%EOF", "application/pdf")),
                ("files", ("NH 753B - Plan & Profile.pdf", b"%PDF-1.5\n%%EOF", "application/pdf")),
            ],
        ).json()
        pav_doc, sch_doc, drw_doc = up["documents"]

        # Extract Pavement Excel and approve the 25 mm BC fact
        assert client.post(f"/api/extraction/{pav_doc['id']}/start").json()["status"] == "COMPLETED"
        pending = client.get(f"/api/reviews/pending?document_id={pav_doc['id']}&target_type=FACT").json()
        assert len(pending) == 1
        assert client.post(f"/api/reviews/FACT/{pending[0]['item_id']}/approve", json={"reviewer_id": "rev1"}).status_code == 200

        # Seed conflicting approved chainages for Schedule A (118+745..120+000) vs Drawing (118+745..122+500)
        db = TestingSessionLocal()
        ev_pav = db.scalar(select(SourceEvidence).where(SourceEvidence.document_id == uuid.UUID(pav_doc["id"])).limit(1))
        for doc_obj, end_ch in ((sch_doc, "120+000"), (drw_doc, "122+500")):
            ev = SourceEvidence(
                document_id=uuid.UUID(doc_obj["id"]),
                extraction_job_id=ev_pav.extraction_job_id,
                page_number=1,
                raw_text=f"118+745 to {end_ch}",
                extraction_method="TEST_SEED",
                confidence=1.0,
            )
            db.add(ev)
            db.flush()
            db.add(
                ExtractedFact(
                    document_id=uuid.UUID(doc_obj["id"]),
                    extraction_job_id=ev_pav.extraction_job_id,
                    evidence_id=ev.id,
                    fact_type="CHAINAGE_SECTION",
                    parameter_name="chainage",
                    raw_value="118+745",
                    context={"end_chainage": end_ch, "alignment_reference": "PROPOSED"},
                    extraction_method="TEST_SEED",
                    confidence=1.0,
                    review_status="APPROVED",
                )
            )
        db.commit()
        db.close()

        # Publish Stage 2
        pub = client.post(f"/api/submissions/{sub['id']}/publish").json()
        assert pub["published_pavement"] == 1
        assert pub["published_chainage"] == 2

        # Run Verification Engine
        ver = client.post(f"/api/verification/submissions/{sub['id']}/run")
        assert ver.status_code == 200
        v_data = ver.json()
        findings_by_id = {f["check_id"]: f for f in v_data["findings"]}
        pavement_findings = [f for f in v_data["findings"] if f["check_id"].startswith("CHK-12")]

        assert v_data["outcome"] == "NEEDS_ATTENTION"
        assert v_data["coverage"]["published_data_available"] is True
        assert v_data["coverage"]["pavement_records"] == 1
        assert v_data["action_required_count"] >= 1

        assert findings_by_id["CHK-01"]["status"] == "NOT PROVIDED"  # missing Traffic, BOQ, etc.
        assert findings_by_id["CHK-02"]["status"] == "REVIEW"  # Schedule A and Drawing are not extracted
        assert len(pavement_findings) == 1
        assert pavement_findings[0]["status"] == "FAIL"
        assert pavement_findings[0]["severity"] == "Critical"
        assert pavement_findings[0]["check_id"].startswith("CHK-12-")
        assert len(pavement_findings[0]["evidences"]) == 1
        assert pavement_findings[0]["assumptions"]
        assert findings_by_id["CHK-31"]["status"] == "FAIL"
        assert findings_by_id["CHK-31"]["severity"] == "Major"
        assert findings_by_id["CHK-31"]["assumptions"]
        # Single-doc pavement layer cannot prove cross-doc consistency
        consistency = [f for f in v_data["findings"] if f["check_id"].startswith("CHK-38")]
        assert consistency
        assert consistency[0]["status"] == "NOT VERIFIABLE"

        # Retrieve persisted results & Markdown report
        rep = client.get(f"/api/verification/submissions/{sub['id']}/report")
        assert rep.status_code == 200
        md = rep.json()["markdown_report"]
        assert "Pavement Design" in md
        assert "CHK-31: Schedule–Drawing Consistency" in md
        assert "Assumptions:" in md
    finally:
        fastapi_app.dependency_overrides.clear()
