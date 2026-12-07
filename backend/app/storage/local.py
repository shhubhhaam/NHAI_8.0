import logging
import shutil
import uuid
from pathlib import Path
from typing import BinaryIO

from app.core.config import get_settings
from app.storage.base import StorageBackend

logger = logging.getLogger(__name__)


class LocalStorageBackend(StorageBackend):
    """Local filesystem storage backend (S3-compatible key layout)."""

    def __init__(self, root_dir: Path | str | None = None) -> None:
        base = Path(root_dir) if root_dir is not None else get_settings().local_storage_dir
        self.root_dir = base.resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_path(self, relative_path: str) -> Path:
        clean_rel = relative_path.lstrip("/\\")
        target = (self.root_dir / clean_rel).resolve()
        if not str(target).startswith(str(self.root_dir)):
            raise ValueError(f"Invalid storage path outside root: {relative_path}")
        return target

    def save(self, relative_path: str, data: bytes | BinaryIO) -> str:
        target = self._resolve_path(relative_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
        try:
            if isinstance(data, (bytes, bytearray)):
                temporary.write_bytes(data)
            else:
                with temporary.open("wb") as out_file:
                    shutil.copyfileobj(data, out_file, length=1024 * 1024)
            temporary.replace(target)
        except Exception:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                logger.exception("Could not remove incomplete upload file %s", temporary)
            raise
        return relative_path.replace("\\", "/")

    def read(self, relative_path: str) -> bytes:
        target = self._resolve_path(relative_path)
        return target.read_bytes()

    def exists(self, relative_path: str) -> bool:
        return self._resolve_path(relative_path).is_file()

    def delete(self, relative_path: str) -> None:
        target = self._resolve_path(relative_path)
        if target.is_file():
            target.unlink()


def get_storage_backend() -> StorageBackend:
    """Factory returning the configured storage backend."""
    settings = get_settings()
    if settings.storage_backend == "local":
        return LocalStorageBackend(settings.local_storage_dir)
    raise NotImplementedError(
        f"Storage backend '{settings.storage_backend}' is not implemented yet."
    )
