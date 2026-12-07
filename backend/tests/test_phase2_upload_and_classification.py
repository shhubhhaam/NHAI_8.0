from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.database.session import Base, get_db
from app.models.core import DocumentCategory
from app.ingestion.classifier import ClassificationResult, classify_document
from app.main import app as fastapi_app
from app.schemas.core import DocumentType
from app.storage.local import LocalStorageBackend, get_storage_backend


@pytest.mark.parametrize(
    ("filename", "expected_type"),
    [
        ("NH 753B Draft DPR (Main Report)-R1.pdf", DocumentType.MAIN_DPR),
        ("NH 753B - Pavement Design Report.pdf", DocumentType.PAVEMENT_REPORT),
        ("NH 753B Traffic Survey Report.pdf", DocumentType.TRAFFIC_REPORT),
        ("Schedule A (NH-753B).pdf", DocumentType.SCHEDULE_A),
        ("Schedule B (NH-753B).pdf", DocumentType.SCHEDULE_B),
        ("Schedule C (NH-753B).pdf", DocumentType.SCHEDULE_C),
        ("Schedule D (NH-753B).pdf", DocumentType.SCHEDULE_D),
        ("Curve Reports NH-753B.xlsx", DocumentType.CURVE_REPORT),
        ("NH-753B Alignment R11.kmz", DocumentType.ALIGNMENT),
        ("NH 753B - Plan & Profile.pdf", DocumentType.ENGINEERING_DRAWING),
        ("Netrang Road Furniture Drawing.pdf", DocumentType.ENGINEERING_DRAWING),
        ("Cost Estimate - Road works (R4) (15.09.2026).xlsx", DocumentType.BOQ_ESTIMATE),
        ("PATSC PPT (NH-753B) Netrang-Sagbara (R02).pptx", DocumentType.PATSC_PRESENTATION),
        ("NH 753B TCS -02-09-2026.pdf", DocumentType.TYPICAL_CROSS_SECTION),
    ],
)
def test_classifier_matches_sample_dpr_filenames(filename: str, expected_type: DocumentType) -> None:
    ext = Path(filename).suffix
    result = classify_document(filename=filename, extension=ext)
    assert result.document_type == expected_type
    assert result.confidence >= 0.85


def test_classifier_content_and_llm_fallback() -> None:
    content_res = classify_document(
        filename="scan_001.pdf",
        extension=".pdf",
        content_preview="IRC:37 Pavement Design using MSA and Bituminous Concrete layer.",
    )
    assert content_res.document_type == DocumentType.PAVEMENT_REPORT
    assert content_res.method == "CONTENT_PATTERN"

    def fake_llm(fname: str, ext: str, preview: str | None) -> ClassificationResult:
        return ClassificationResult(
            document_type=DocumentType.HYDROLOGY_DRAINAGE,
            confidence=0.78,
            method="LLM_FALLBACK",
            matched_signals=["llm:culvert"],
        )

    llm_res = classify_document(
        filename="appendix_x.pdf",
        extension=".pdf",
        content_preview="General notes",
        llm_fallback=fake_llm,
    )
    assert llm_res.document_type == DocumentType.HYDROLOGY_DRAINAGE
    assert llm_res.method == "LLM_FALLBACK"


def test_upload_deduplication_override_and_status(tmp_path: Path) -> None:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={"schema_translate_map": {"core": None, "staging": None, "engineering": None, "knowledge": None, "verification": None}},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        db.add_all(
            [
                DocumentCategory(
                    code=document_type.value,
                    label=document_type.name.replace("_", " ").title(),
                    sort_order=index,
                    is_active=True,
                )
                for index, document_type in enumerate(DocumentType)
            ]
        )
        db.commit()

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

        categories_resp = client.get("/api/documents/categories")
        assert categories_resp.status_code == 200
        assert "MAIN_DPR" in {category["code"] for category in categories_resp.json()}

        # 1. Create project & submission
        prj_resp = client.post(
            "/api/projects",
            json={"project_code": "PRJ_0001", "name": "NH-753B Netrang-Sagbara"},
        )
        assert prj_resp.status_code == 201
        project_id = prj_resp.json()["id"]

        sub_resp = client.post(
            "/api/submissions",
            json={
                "project_id": project_id,
                "submission_code": "SUB_0001",
                "submission_revision": "R1",
            },
        )
        assert sub_resp.status_code == 201
        submission_id = sub_resp.json()["id"]

        # 2. Upload unique + duplicate + unclassified files
        payload_bytes = b"%PDF-1.4\nPavement Design Report bytes\n%%EOF"
        upload_resp = client.post(
            "/api/documents/upload",
            data={"submission_id": submission_id},
            files=[
                ("files", ("NH 753B - Pavement Design Report.pdf", payload_bytes, "application/pdf")),
                ("files", ("duplicate_copy.pdf", payload_bytes, "application/pdf")),
                ("files", ("misc_notes.pdf", b"Some unknown notes", "application/pdf")),
            ],
        )
        assert upload_resp.status_code == 201
        up_data = upload_resp.json()
        assert up_data["total_uploaded"] == 3
        assert up_data["duplicates_detected"] == 1

        docs = up_data["documents"]
        assert docs[0]["document_code"] == "DOC_001"
        assert docs[0]["document_type"] == "PAVEMENT_REPORT"
        assert docs[0]["is_duplicate"] is False
        assert storage.read(docs[0]["storage_path"]) == payload_bytes

        assert docs[1]["document_code"] == "DOC_002"
        assert docs[1]["is_duplicate"] is True
        assert docs[1]["duplicate_of_document_id"] == docs[0]["id"]
        assert docs[1]["status"] == "DUPLICATE_DETECTED"

        assert docs[2]["document_type"] == "UNCLASSIFIED"

        # 3. Manual classification override
        patch_resp = client.patch(
            f"/api/documents/{docs[2]['id']}/classification",
            json={"document_type": "MAIN_DPR", "confidence": 1.0},
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["document_type"] == "MAIN_DPR"
        assert patch_resp.json()["classification_method"] == "MANUAL"

        # 4. Submission status summary
        status_resp = client.get(f"/api/submissions/{submission_id}/status")
        assert status_resp.status_code == 200
        st = status_resp.json()
        assert st["total_documents"] == 3
        assert st["duplicate_documents"] == 1
        assert st["unclassified_documents"] == 1
        assert st["documents_by_type"] == {
            "PAVEMENT_REPORT": 1,
            "UNCLASSIFIED": 1,
            "MAIN_DPR": 1,
        }
    finally:
        fastapi_app.dependency_overrides.clear()
