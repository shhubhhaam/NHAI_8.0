from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.database.session import Base
import app.models  # noqa: F401
from app.main import app as fastapi_app
from app.storage.local import LocalStorageBackend

client = TestClient(fastapi_app)


def test_health_endpoint() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


def test_core_tables_registered_in_metadata() -> None:
    expected_tables = {"core.projects", "core.submissions", "core.documents"}
    assert expected_tables.issubset(set(Base.metadata.tables.keys()))


def test_local_storage_preserves_bytes_and_blocks_traversal(tmp_path: Path) -> None:
    storage = LocalStorageBackend(tmp_path)
    rel_path = "PRJ_0001/SUB_0001/DOC_001_report.pdf"
    payload = b"%PDF-1.4\nSample unmodified DPR bytes\n%%EOF"

    saved_key = storage.save(rel_path, payload)
    assert saved_key == rel_path
    assert storage.exists(rel_path) is True
    assert storage.read(rel_path) == payload

    with pytest.raises(ValueError, match="outside root"):
        storage.save("../../escape.txt", b"bad")

    storage.delete(rel_path)
    assert storage.exists(rel_path) is False
