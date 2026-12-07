import io
from pathlib import Path

from fastapi.testclient import TestClient
import fitz
import openpyxl
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.api import extraction as extraction_api
from app.database.session import Base, get_db
from app.main import app as fastapi_app
from app.storage.local import LocalStorageBackend, get_storage_backend


def _build_sample_pdf_bytes() -> bytes:
    """Create an in-memory PDF with digital text, a bordered table, and a blank 2nd page."""
    doc = fitz.open()
    page1 = doc.new_page(width=595, height=842)
    page1.insert_text((50, 60), "NH-753B Pavement Design Report", fontsize=14)

    # Draw a 3x2 bordered table
    x0, y0, col_w, row_h = 50, 100, 180, 30
    rows = [
        ["Layer", "Thickness"],
        ["Bituminous Concrete", "40 mm"],
        ["Dense Bituminous Macadam", "100 mm"],
    ]
    for r_idx, row in enumerate(rows):
        for c_idx, cell in enumerate(row):
            rect = fitz.Rect(
                x0 + c_idx * col_w,
                y0 + r_idx * row_h,
                x0 + (c_idx + 1) * col_w,
                y0 + (r_idx + 1) * row_h,
            )
            page1.draw_rect(rect)
            page1.insert_text((rect.x0 + 6, rect.y0 + 20), cell, fontsize=11)

    # Page 2 intentionally blank to trigger EMPTY_OR_SCANNED_PAGE warning
    doc.new_page(width=595, height=842)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _build_sample_excel_bytes() -> bytes:
    """Create an in-memory Excel workbook with curve/pavement parameters."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Pavement"
    ws.append(["Layer", "Thickness", "Cost_INR"])
    ws.append(["Bituminous Concrete", "40 mm", 1250000])
    ws.append(["DBM", "100 mm", 2400000])
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def test_phase3_pdf_excel_and_corrupted_extraction(tmp_path: Path, monkeypatch) -> None:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={"schema_translate_map": {"core": None, "staging": None, "engineering": None, "knowledge": None, "verification": None}},
    )
    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(connection, _record) -> None:
        connection.execute("PRAGMA foreign_keys=ON")

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(extraction_api, "SessionLocal", TestingSessionLocal)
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

        pdf_bytes = _build_sample_pdf_bytes()
        xlsx_bytes = _build_sample_excel_bytes()
        bad_pdf_bytes = b"not-a-valid-pdf-header"

        up = client.post(
            "/api/documents/upload",
            data={"submission_id": sub["id"]},
            files=[
                ("files", ("NH 753B - Pavement Design Report.pdf", pdf_bytes, "application/pdf")),
                ("files", ("Curve Reports NH-753B.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
                ("files", ("corrupted.pdf", bad_pdf_bytes, "application/pdf")),
            ],
        ).json()
        pdf_doc, xlsx_doc, bad_doc = up["documents"]

        # 1. Extract every document in the submission as one tracked batch
        batch_response = client.post(f"/api/extraction/submissions/{sub['id']}/start")
        assert batch_response.status_code == 202
        batch = batch_response.json()
        assert batch["total_jobs"] == 3
        assert batch["pending_jobs"] == 3

        batch_status = client.get(
            f"/api/extraction/submissions/{sub['id']}/batches/{batch['batch_id']}"
        )
        assert batch_status.status_code == 200
        assert batch_status.json()["completed_jobs"] == 2
        assert batch_status.json()["failed_jobs"] == 1
        assert {job["filename"]: job["status"] for job in batch_status.json()["jobs"]} == {
            "NH 753B - Pavement Design Report.pdf": "COMPLETED",
            "Curve Reports NH-753B.xlsx": "COMPLETED",
            "corrupted.pdf": "FAILED",
        }

        pdf_job = next(
            job
            for job in batch_status.json()["jobs"]
            if job["document_id"] == pdf_doc["id"]
        )
        pdf_results = client.get(f"/api/extraction/{pdf_doc['id']}/results").json()
        assert pdf_results["job"]["id"] == pdf_job["id"]
        assert pdf_job["status"] == "COMPLETED"
        assert storage.exists(pdf_results["job"]["raw_artifact_path"])

        pdf_res = pdf_results
        assert len(pdf_res["text_blocks"]) >= 1
        assert any("Pavement Design Report" in b["text"] for b in pdf_res["text_blocks"])
        assert len(pdf_res["tables"]) >= 1
        assert pdf_res["tables"][0]["headers"] == ["Layer", "Thickness"]
        assert any(f["numeric_value"] == 40.0 and f["unit"] == "mm" for f in pdf_res["facts"])
        assert any(w["check_name"] == "EMPTY_OR_SCANNED_PAGE" for w in pdf_res["warnings"])

        # 2. The latest completed run is presented without stale queue duplicates
        first_pending_facts = client.get(
            f"/api/reviews/pending?document_id={pdf_doc['id']}&target_type=FACT"
        ).json()
        assert len(first_pending_facts) == 2
        rerun = client.post(f"/api/extraction/{pdf_doc['id']}/start").json()
        assert rerun["status"] == "COMPLETED"
        latest_pending_facts = client.get(
            f"/api/reviews/pending?document_id={pdf_doc['id']}&target_type=FACT"
        ).json()
        assert len(latest_pending_facts) == 2
        assert not {
            item["item_id"] for item in first_pending_facts
        }.intersection(item["item_id"] for item in latest_pending_facts)

        # 3. Batch extraction includes Excel results
        xl_res = client.get(f"/api/extraction/{xlsx_doc['id']}/results").json()
        assert xl_res["job"]["status"] == "COMPLETED"
        assert len(xl_res["tables"]) == 1
        assert xl_res["tables"][0]["sheet_name"] == "Pavement"
        assert xl_res["tables"][0]["row_count"] == 2
        assert any(f["numeric_value"] == 40.0 and f["unit"] == "mm" for f in xl_res["facts"])

        # 4. One corrupt file fails without stopping the rest of the batch
        bad_res = client.get(f"/api/extraction/{bad_doc['id']}/results").json()
        assert bad_res["job"]["status"] == "FAILED"
        assert any(w["check_name"] == "FILE_READABILITY" and w["severity"] == "ERROR" for w in bad_res["warnings"])
    finally:
        fastapi_app.dependency_overrides.clear()
