from pathlib import Path

from fastapi.testclient import TestClient
import pymupdf
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.api.knowledge import get_embedding_provider
from app.database.session import Base, get_db
from app.ingestion.embeddings.model import DeterministicHashEmbeddingProvider
from app.main import app as fastapi_app
from app.storage.local import LocalStorageBackend, get_storage_backend


def _build_main_dpr_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text(
        (50, 80),
        "The proposed highway includes lined drainage provisions at selected low-lying locations.",
        fontsize=11,
    )
    page.insert_text(
        (50, 140),
        "Unapproved draft note that must not be embedded before review.",
        fontsize=11,
    )
    out = doc.tobytes()
    doc.close()
    return out


def test_phase7_selective_embeddings_dedup_withdrawal_and_hybrid_search(tmp_path: Path) -> None:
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
    embedder = DeterministicHashEmbeddingProvider()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    fastapi_app.dependency_overrides[get_db] = override_get_db
    fastapi_app.dependency_overrides[get_storage_backend] = lambda: storage
    fastapi_app.dependency_overrides[get_embedding_provider] = lambda: embedder

    try:
        client = TestClient(fastapi_app)
        prj = client.post("/api/projects", json={"project_code": "NH-753B", "name": "Netrang-Sagbara"}).json()
        sub = client.post(
            "/api/submissions",
            json={"project_id": prj["id"], "submission_code": "SUB_0001", "submission_revision": "R1"},
        ).json()

        up = client.post(
            "/api/documents/upload",
            data={"submission_id": sub["id"]},
            files=[("files", ("Main DPR Report.pdf", _build_main_dpr_pdf(), "application/pdf"))],
        ).json()
        doc_id = up["documents"][0]["id"]
        assert client.post(f"/api/extraction/{doc_id}/start").json()["status"] == "COMPLETED"

        # Approve only the drainage block; leave the second block PENDING_REVIEW
        pending_blocks = client.get(f"/api/reviews/pending?document_id={doc_id}&target_type=TEXT_BLOCK").json()
        drainage_blk = next(b for b in pending_blocks if "drainage" in b["raw_payload"]["text"].lower())
        assert client.post(
            f"/api/reviews/TEXT_BLOCK/{drainage_blk['item_id']}/approve",
            json={"reviewer_id": "rev1"},
        ).status_code == 200

        # 1. Index embeddings -> only 1 approved block embedded
        idx1 = client.post(f"/api/knowledge/submissions/{sub['id']}/index-embeddings").json()
        assert idx1["embedded_count"] == 1
        assert idx1["skipped_unchanged_count"] == 0

        # 2. Re-run indexing -> unchanged chunk skipped (no duplicate embedding)
        idx2 = client.post(f"/api/knowledge/submissions/{sub['id']}/index-embeddings").json()
        assert idx2["embedded_count"] == 0
        assert idx2["skipped_unchanged_count"] == 1

        # 3. Seed a reference standard clause
        std_resp = client.post(
            "/api/knowledge/standards",
            json={
                "standard_code": "IRC:SP:73-2018",
                "edition": "2018",
                "clause_number": "6.3",
                "title": "Drainage Provisions",
                "content": "Lined roadside drains shall be provided in low-lying stretches.",
            },
        )
        assert std_resp.status_code == 201

        # 4. Hybrid search returns approved chunk + reference standard
        srch = client.post(
            "/api/knowledge/search",
            json={"query": "drainage provisions low-lying locations", "project_id": prj["id"], "top_k": 5},
        ).json()
        assert len(srch["semantic_chunks"]) == 1
        assert "drainage" in srch["semantic_chunks"][0]["content"].lower()
        assert len(srch["reference_standards"]) == 1
        assert srch["reference_standards"][0]["metadata"]["standard_code"] == "IRC:SP:73-2018"

        # 5. Withdraw/reject the block & re-index -> old vector withdrawn and excluded from search
        assert client.post(
            f"/api/reviews/TEXT_BLOCK/{drainage_blk['item_id']}/reject",
            json={"reviewer_id": "rev1", "reason": "Superseded"},
        ).status_code == 200
        idx3 = client.post(f"/api/knowledge/submissions/{sub['id']}/index-embeddings").json()
        assert idx3["withdrawn_count"] == 1

        srch2 = client.post(
            "/api/knowledge/search",
            json={"query": "drainage provisions", "project_id": prj["id"], "top_k": 5},
        ).json()
        assert len(srch2["semantic_chunks"]) == 0
    finally:
        fastapi_app.dependency_overrides.clear()
