from pathlib import Path

from fastapi.testclient import TestClient
import pymupdf
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.database.session import Base, get_db
from app.api.reviews import _BATCH_APPROVE_CHUNK_SIZE, _chunks
from app.main import app as fastapi_app
from app.storage.local import LocalStorageBackend, get_storage_backend


def test_batch_approve_ids_are_split_into_safe_query_chunks() -> None:
    item_ids = list(range(20_001))
    chunks = list(_chunks(item_ids, _BATCH_APPROVE_CHUNK_SIZE))

    assert [len(chunk) for chunk in chunks] == [5000, 5000, 5000, 5000, 1]
    assert [item_id for chunk in chunks for item_id in chunk] == item_ids


def _build_pavement_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 60), "Pavement Design Report", fontsize=14)
    x0, y0, col_w, row_h = 50, 100, 180, 30
    rows = [
        ["Layer", "Thickness"],
        ["Bituminous Concrete", "400 mm"],  # simulated OCR/table misread to be corrected to 40 mm
        ["DBM", "100 mm"],
    ]
    for r_idx, row in enumerate(rows):
        for c_idx, cell in enumerate(row):
            rect = pymupdf.Rect(
                x0 + c_idx * col_w,
                y0 + r_idx * row_h,
                x0 + (c_idx + 1) * col_w,
                y0 + (r_idx + 1) * row_h,
            )
            page.draw_rect(rect)
            page.insert_text((rect.x0 + 6, rect.y0 + 20), cell, fontsize=11)
    out = doc.tobytes()
    doc.close()
    return out


def test_phase5_review_workflow_and_page_preview(tmp_path: Path) -> None:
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
        up = client.post(
            "/api/documents/upload",
            data={"submission_id": sub["id"]},
            files=[("files", ("NH 753B - Pavement Design Report.pdf", _build_pavement_pdf_bytes(), "application/pdf"))],
        ).json()
        doc_id = up["documents"][0]["id"]
        assert client.post(f"/api/extraction/{doc_id}/start").json()["status"] == "COMPLETED"

        # 1. List pending facts
        pending_facts = client.get(f"/api/reviews/pending?document_id={doc_id}&target_type=FACT").json()
        assert len(pending_facts) == 2
        pending_refs = client.get(
            f"/api/reviews/pending/refs?submission_id={sub['id']}&target_type=FACT"
        )
        assert pending_refs.status_code == 200
        assert {ref["item_id"] for ref in pending_refs.json()} == {
            item["item_id"] for item in pending_facts
        }
        high_confidence_refs = client.get(
            f"/api/reviews/pending/refs?submission_id={sub['id']}"
            "&target_type=FACT&min_confidence=0.99"
        )
        assert high_confidence_refs.status_code == 200
        assert {ref["item_id"] for ref in high_confidence_refs.json()} == {
            item["item_id"] for item in pending_facts if item["confidence"] >= 0.99
        }
        first_page = client.get(
            f"/api/reviews/pending?document_id={doc_id}&target_type=FACT&limit=1&offset=0"
        ).json()
        second_page = client.get(
            f"/api/reviews/pending?document_id={doc_id}&target_type=FACT&limit=1&offset=1"
        ).json()
        assert [item["item_id"] for item in first_page + second_page] == [
            item["item_id"] for item in pending_facts
        ]
        fact_400 = next(f for f in pending_facts if f["raw_payload"]["numeric_value"] == 400.0)
        fact_100 = next(f for f in pending_facts if f["raw_payload"]["numeric_value"] == 100.0)

        # 2. Correct 400 mm -> 40 mm without overwriting raw_value
        corr = client.patch(
            f"/api/reviews/FACT/{fact_400['item_id']}",
            json={
                "reviewer_id": "officer_sharma",
                "corrected_payload": {"numeric_value": 40.0, "unit": "mm"},
                "reason": "Source PDF table misread 40 mm as 400 mm",
            },
        )
        assert corr.status_code == 200
        corr_data = corr.json()
        assert corr_data["raw_payload"]["numeric_value"] == 400.0
        assert corr_data["corrected_payload"] == {"numeric_value": 40.0, "unit": "mm"}
        assert corr_data["review_status"] == "NEEDS_CORRECTION"
        assert len(corr_data["history"]) == 1
        assert corr_data["history"][0]["decision"] == "CORRECTED"
        assert corr_data["history"][0]["reviewer_id"] == "fbb7b302-2982-4c9f-b8d0-13cf63f586d6"

        # 3. Approve corrected fact
        appr = client.post(
            f"/api/reviews/FACT/{fact_400['item_id']}/approve",
            json={"reviewer_id": "officer_sharma", "reason": "Verified against page 1"},
        )
        assert appr.status_code == 200
        assert appr.json()["review_status"] == "APPROVED"
        assert len(appr.json()["history"]) == 2
        assert all(
            decision["reviewer_id"] == "fbb7b302-2982-4c9f-b8d0-13cf63f586d6"
            for decision in appr.json()["history"]
        )

        # 4. Reject another item & verify batch approve gate skips rejected/low-confidence
        rej = client.post(
            f"/api/reviews/FACT/{fact_100['item_id']}/reject",
            json={"reviewer_id": "officer_sharma", "reason": "Duplicate row"},
        )
        assert rej.status_code == 200
        assert rej.json()["review_status"] == "REJECTED"

        pending_tables = client.get(f"/api/reviews/pending?document_id={doc_id}&target_type=TABLE").json()
        assert len(pending_tables) == 1
        batch = client.post(
            "/api/reviews/batch-approve",
            json={
                "reviewer_id": "officer_sharma",
                "min_confidence": 0.90,
                "items": [
                    {"target_type": "TABLE", "item_id": pending_tables[0]["item_id"]},
                    {"target_type": "FACT", "item_id": fact_100["item_id"]},
                ],
            },
        )
        assert batch.status_code == 200
        b_data = batch.json()
        assert b_data["approved_count"] == 1
        assert b_data["skipped_count"] == 1
        assert b_data["skipped"][0]["reason"] == "Item is REJECTED"
        assert client.get(
            f"/api/reviews/pending?document_id={doc_id}&target_type=TABLE"
        ).json() == []

        # 5. Render PDF page image with highlight box
        img_resp = client.get(f"/api/documents/{doc_id}/pages/1/image?highlight=50,100,410,190")
        assert img_resp.status_code == 200
        assert img_resp.headers["content-type"] == "image/png"
        assert img_resp.content.startswith(b"\x89PNG")
    finally:
        fastapi_app.dependency_overrides.clear()
