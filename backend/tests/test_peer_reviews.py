from pathlib import Path
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.auth import AuthenticatedUser, get_current_user
from app.database.session import Base, get_db
from app.main import app
from app.models.core import Document, UserRole
from app.storage.local import LocalStorageBackend, get_storage_backend

OWNER = AuthenticatedUser(
    user_id=uuid.UUID("fbb7b302-2982-4c9f-b8d0-13cf63f586d6"),
    email="owner@example.test",
    role="reviewer",
)
PEER = AuthenticatedUser(
    user_id=uuid.UUID("f65f1fda-d9c0-4647-89ee-957e246b05cb"),
    email="peer@example.test",
    role="reviewer",
)
OTHER_REVIEWER = AuthenticatedUser(
    user_id=uuid.UUID("cd6a4e76-1ca7-46b4-a668-560b0bfcecf9"),
    email="other@example.test",
    role="reviewer",
)
ADMIN = AuthenticatedUser(
    user_id=uuid.UUID("7f35c958-0e91-44e1-b858-9580e727e711"),
    email="admin@example.test",
    role="admin",
)


def test_peer_review_assignment_is_independent_scoped_and_auditable(
    tmp_path: Path,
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
    current_user = {"value": OWNER}

    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_storage_backend] = lambda: storage
    app.dependency_overrides[get_current_user] = lambda: current_user["value"]

    try:
        with testing_session() as db:
            db.add_all(
                [
                    UserRole(user_id=user.user_id, email=user.email, role=user.role)
                    for user in (OWNER, PEER, OTHER_REVIEWER, ADMIN)
                ]
            )
            db.commit()

        client = TestClient(app)
        project = client.post(
            "/api/projects",
            json={"project_code": "PEER-REVIEW", "name": "Peer review project"},
        ).json()
        submissions = [
            client.post(
                "/api/submissions",
                json={
                    "project_id": project["id"],
                    "submission_code": "DPR",
                    "submission_revision": f"R{index}",
                },
            ).json()
            for index in range(1, 4)
        ]
        document_path = storage.save("peer-review/main.pdf", b"%PDF-1.4\npeer review")
        with testing_session() as db:
            db.add(
                Document(
                    project_id=uuid.UUID(project["id"]),
                    submission_id=uuid.UUID(submissions[0]["id"]),
                    document_code="DOC_001",
                    filename="Main DPR.pdf",
                    document_type="MAIN_DPR",
                    file_hash="b" * 64,
                    file_size=20,
                    extension="pdf",
                    mime_type="application/pdf",
                    storage_path=document_path,
                    status="EXTRACTED",
                )
            )
            db.commit()

        current_user["value"] = PEER
        profile_response = client.put(
            "/api/peer-reviews/profile",
            json={
                "rank_or_equivalent": "Chief Engineer equivalent",
                "retired_government_officer": True,
                "highway_bridge_experience_years": 9,
            },
        )
        assert profile_response.status_code == 200
        assert profile_response.json()["qualification_status"] == "PENDING"

        current_user["value"] = ADMIN
        not_yet_eligible = client.post(
            "/api/peer-reviews/assignments",
            json={
                "submission_id": submissions[0]["id"],
                "reviewer_user_id": str(PEER.user_id),
            },
        )
        assert not_yet_eligible.status_code == 409
        rejected_eligibility = client.patch(
            f"/api/peer-reviews/reviewers/{PEER.user_id}/qualification",
            json={"status": "VERIFIED"},
        )
        assert rejected_eligibility.status_code == 422

        current_user["value"] = PEER
        client.put(
            "/api/peer-reviews/profile",
            json={
                "rank_or_equivalent": "Chief Engineer equivalent",
                "retired_government_officer": True,
                "highway_bridge_experience_years": 12,
            },
        )
        current_user["value"] = ADMIN
        verified = client.patch(
            f"/api/peer-reviews/reviewers/{PEER.user_id}/qualification",
            json={"status": "VERIFIED", "notes": "Credentials checked by admin."},
        )
        assert verified.status_code == 200
        assert verified.json()["qualification_status"] == "VERIFIED"

        assignments = []
        for submission in submissions[:2]:
            response = client.post(
                "/api/peer-reviews/assignments",
                json={
                    "submission_id": submission["id"],
                    "reviewer_user_id": str(PEER.user_id),
                },
            )
            assert response.status_code == 201
            assignments.append(response.json())
        over_limit = client.post(
            "/api/peer-reviews/assignments",
            json={
                "submission_id": submissions[2]["id"],
                "reviewer_user_id": str(PEER.user_id),
            },
        )
        assert over_limit.status_code == 409

        assignment_id = assignments[0]["id"]
        current_user["value"] = OTHER_REVIEWER
        assert client.get(f"/api/peer-reviews/assignments/{assignment_id}").status_code == 404
        assert client.get(
            f"/api/peer-reviews/assignments/{assignment_id}/documents/"
            f"{assignments[0]['documents'][0]['id']}/file"
        ).status_code == 404
        assert client.get(f"/api/documents/{assignments[0]['documents'][0]['id']}").status_code == 404

        current_user["value"] = PEER
        assignment = client.get(f"/api/peer-reviews/assignments/{assignment_id}")
        assert assignment.status_code == 200
        assert len(assignment.json()["items"]) == 9
        source = client.get(
            f"/api/peer-reviews/assignments/{assignment_id}/documents/"
            f"{assignments[0]['documents'][0]['id']}/file"
        )
        assert source.status_code == 409

        first_item = assignment.json()["items"][0]
        before_declaration = client.patch(
            f"/api/peer-reviews/assignments/{assignment_id}/items/{first_item['id']}",
            json={
                "status": "PASS",
                "observation": "Reviewed source.",
                "evidence_reference": "Main DPR.pdf, page 2",
            },
        )
        assert before_declaration.status_code == 409

        declaration_text = "I confirm I had no role in preparing this DPR."
        declaration = client.post(
            f"/api/peer-reviews/assignments/{assignment_id}/declaration",
            json={
                "has_conflict_of_interest": False,
                "involved_in_dpr_preparation": False,
                "independence_declaration": declaration_text,
            },
        )
        assert declaration.status_code == 200
        assert declaration.json()["status"] == "IN_PROGRESS"
        source = client.get(
            f"/api/peer-reviews/assignments/{assignment_id}/documents/"
            f"{assignments[0]['documents'][0]['id']}/file"
        )
        assert source.status_code == 200
        assert source.content == b"%PDF-1.4\npeer review"

        missing_evidence = client.patch(
            f"/api/peer-reviews/assignments/{assignment_id}/items/{first_item['id']}",
            json={"status": "PASS", "observation": "Reviewed source."},
        )
        assert missing_evidence.status_code == 422
        for item in assignment.json()["items"]:
            payload = (
                {
                    "status": "PASS",
                    "observation": "The cited source supports this check.",
                    "evidence_reference": "Main DPR.pdf, page 2",
                }
                if item["id"] == first_item["id"]
                else {
                    "status": "NOT PROVIDED",
                    "observation": "The submitted documents do not provide this evidence.",
                }
            )
            saved = client.patch(
                f"/api/peer-reviews/assignments/{assignment_id}/items/{item['id']}",
                json=payload,
            )
            assert saved.status_code == 200

        submitted = client.post(f"/api/peer-reviews/assignments/{assignment_id}/submit")
        assert submitted.status_code == 200
        assert submitted.json()["status"] == "SUBMITTED"
        locked = client.patch(
            f"/api/peer-reviews/assignments/{assignment_id}/items/{first_item['id']}",
            json={
                "status": "REVIEW",
                "observation": "Post-submission editing is blocked.",
                "evidence_reference": "Main DPR.pdf, page 2",
            },
        )
        assert locked.status_code == 409

        current_user["value"] = ADMIN
        read_only_detail = client.get(f"/api/peer-reviews/assignments/{assignment_id}")
        assert read_only_detail.status_code == 200
        admin_write = client.post(
            f"/api/peer-reviews/assignments/{assignment_id}/submit"
        )
        assert admin_write.status_code == 403

        current_user["value"] = PEER
        conflict_assignment_id = assignments[1]["id"]
        conflict = client.post(
            f"/api/peer-reviews/assignments/{conflict_assignment_id}/declaration",
            json={
                "has_conflict_of_interest": True,
                "involved_in_dpr_preparation": False,
                "independence_declaration": "I disclose a conflict with this assignment.",
            },
        )
        assert conflict.status_code == 200
        assert conflict.json()["status"] == "CONFLICT_REPORTED"
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
