from pathlib import Path
import uuid
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.auth import (
    AuthenticatedUser,
    SupabaseIdentity,
    get_current_user,
    get_supabase_identity,
)
from app.core.config import Settings
from app.database.session import Base, get_db
from app.main import app
from app.models.core import UserRole
from app.storage.local import LocalStorageBackend, get_storage_backend

REVIEWER_A = AuthenticatedUser(
    user_id=uuid.UUID("fbb7b302-2982-4c9f-b8d0-13cf63f586d6"),
    email="reviewer-a@example.test",
    role="reviewer",
)
REVIEWER_B = AuthenticatedUser(
    user_id=uuid.UUID("f65f1fda-d9c0-4647-89ee-957e246b05cb"),
    email="reviewer-b@example.test",
    role="reviewer",
)
ADMIN = AuthenticatedUser(
    user_id=uuid.UUID("7f35c958-0e91-44e1-b858-9580e727e711"),
    email="admin@example.test",
    role="admin",
)


def test_reviewers_are_isolated_and_admin_is_read_only(
    tmp_path: Path, monkeypatch
) -> None:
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

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_storage_backend] = lambda: storage

    try:
        client = TestClient(app)
        app.dependency_overrides.pop(get_current_user, None)
        assert client.get("/api/auth/me").status_code == 401
        monkeypatch.setattr(
            "app.core.auth.get_settings",
            lambda: Settings(
                supabase_url="https://example.supabase.co",
                supabase_anon_key="public-anon-key",
            ),
        )
        with patch("app.core.auth.httpx.get") as auth_request:
            auth_request.return_value.status_code = 401
            assert client.get(
                "/api/auth/me",
                headers={"Authorization": "Bearer expired-token"},
            ).status_code == 401

        app.dependency_overrides[get_supabase_identity] = lambda: SupabaseIdentity(
            user_id=REVIEWER_B.user_id,
            email=REVIEWER_B.email,
        )
        registration = client.post(
            "/api/auth/register",
            json={"user_id": str(ADMIN.user_id), "role": "admin"},
        )
        assert registration.status_code == 201
        assert registration.json()["role"] == "reviewer"
        assert registration.json()["user_id"] == str(REVIEWER_B.user_id)
        with testing_session() as db:
            assert db.get(UserRole, REVIEWER_B.user_id).role == "reviewer"

        with testing_session() as db:
            db.add(
                UserRole(
                    user_id=ADMIN.user_id,
                    email=ADMIN.email,
                    role="admin",
                )
            )
            db.commit()
        app.dependency_overrides[get_supabase_identity] = lambda: SupabaseIdentity(
            user_id=ADMIN.user_id,
            email=ADMIN.email,
        )
        assert client.post("/api/auth/register").status_code == 409
        with testing_session() as db:
            assert db.get(UserRole, ADMIN.user_id).role == "admin"

        app.dependency_overrides[get_current_user] = lambda: REVIEWER_A
        created = client.post(
            "/api/projects",
            json={"project_code": "ROAD-A", "name": "Reviewer A project"},
        )
        assert created.status_code == 201
        project_id = created.json()["id"]
        submission = client.post(
            "/api/submissions",
            json={
                "project_id": project_id,
                "submission_code": "DPR",
                "submission_revision": "R1",
            },
        )
        assert submission.status_code == 201

        app.dependency_overrides[get_current_user] = lambda: REVIEWER_B
        assert client.get("/api/projects").json() == []
        assert client.get(f"/api/projects/{project_id}").status_code == 404
        assert client.post(
            "/api/submissions",
            json={
                "project_id": project_id,
                "submission_code": "DPR",
                "submission_revision": "R2",
            },
        ).status_code == 404

        app.dependency_overrides[get_current_user] = lambda: ADMIN
        assert len(client.get("/api/projects").json()) == 1
        assert client.get("/api/reviews/monitor").status_code == 200
        assert client.get("/api/reviews/pending").status_code == 403
        assert client.patch(
            f"/api/projects/{project_id}",
            json={"name": "Admin edit is forbidden"},
        ).status_code == 403
        assert client.post(
            "/api/documents/upload",
            data={"submission_id": submission.json()["id"]},
            files=[("files", ("blocked.pdf", b"pdf", "application/pdf"))],
        ).status_code == 403
        assert client.post(
            "/api/reviews/FACT/00000000-0000-0000-0000-000000000001/approve",
            json={"reason": "Admin cannot review"},
        ).status_code == 403
        assert client.post(
            f"/api/verification/submissions/{submission.json()['id']}/run"
        ).status_code == 403
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
