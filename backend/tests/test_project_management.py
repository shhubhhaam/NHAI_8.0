from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.database.session import Base, get_db
from app.main import app as fastapi_app
from app.storage.local import LocalStorageBackend, get_storage_backend


def test_project_management_lists_updates_and_deletes_project_data(tmp_path: Path) -> None:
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
    testing_session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    storage = LocalStorageBackend(tmp_path)

    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    fastapi_app.dependency_overrides[get_db] = override_get_db
    fastapi_app.dependency_overrides[get_storage_backend] = lambda: storage

    try:
        client = TestClient(fastapi_app)
        project_response = client.post(
            "/api/projects",
            json={"project_code": "ROAD-01", "name": "Road project"},
        )
        assert project_response.status_code == 201
        project = project_response.json()

        updated_response = client.patch(
            f"/api/projects/{project['id']}",
            json={"name": "Updated road project", "state": "Gujarat"},
        )
        assert updated_response.status_code == 200
        assert updated_response.json()["name"] == "Updated road project"

        submission_response = client.post(
            "/api/submissions",
            json={
                "project_id": project["id"],
                "submission_code": "DPR",
                "submission_revision": "01",
            },
        )
        assert submission_response.status_code == 201
        submission = submission_response.json()

        upload_response = client.post(
            "/api/documents/upload",
            data={"submission_id": submission["id"]},
            files=[("files", ("dpr.pdf", b"pdf content", "application/pdf"))],
        )
        assert upload_response.status_code == 201
        first_document = upload_response.json()["documents"][0]
        stored_path = first_document["storage_path"]

        second_upload_response = client.post(
            "/api/documents/upload",
            data={"submission_id": submission["id"]},
            files=[("files", ("appendix.pdf", b"second pdf content", "application/pdf"))],
        )
        assert second_upload_response.status_code == 201
        second_stored_path = second_upload_response.json()["documents"][0]["storage_path"]

        register_response = client.get(
            f"/api/documents/submission/{submission['id']}"
        )
        assert register_response.status_code == 200
        assert len(register_response.json()) == 2

        document_delete_response = client.delete(
            f"/api/documents/{first_document['id']}"
        )
        assert document_delete_response.status_code == 200
        assert document_delete_response.json() == {
            "document_id": first_document["id"],
            "filename": "dpr.pdf",
            "cleanup_pending": False,
        }
        assert not storage.exists(stored_path)
        assert storage.exists(second_stored_path)

        submissions_response = client.get(
            f"/api/projects/{project['id']}/submissions"
        )
        assert submissions_response.status_code == 200
        assert submissions_response.json()[0]["document_count"] == 1
        assert len(
            client.get(f"/api/documents/submission/{submission['id']}").json()
        ) == 1

        delete_response = client.delete(f"/api/projects/{project['id']}")
        assert delete_response.status_code == 200
        assert delete_response.json() == {
            "project_id": project["id"],
            "deleted_submissions": 1,
            "deleted_documents": 1,
            "deleted_files": 1,
            "cleanup_pending": False,
        }
        assert not storage.exists(stored_path)
        assert not storage.exists(second_stored_path)
        assert client.get(f"/api/projects/{project['id']}").status_code == 404
    finally:
        fastapi_app.dependency_overrides.clear()
        engine.dispose()
