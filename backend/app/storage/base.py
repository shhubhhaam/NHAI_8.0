from abc import ABC, abstractmethod
from typing import BinaryIO


class StorageBackend(ABC):
    """Abstract interface for immutable DPR file and artifact storage."""

    @abstractmethod
    def save(self, relative_path: str, data: bytes | BinaryIO) -> str:
        """Persist bytes or stream at relative_path without modifying content.

        Returns the canonical storage path/key.
        """

    @abstractmethod
    def read(self, relative_path: str) -> bytes:
        """Read and return raw bytes from storage."""

    @abstractmethod
    def exists(self, relative_path: str) -> bool:
        """Return True if an object exists at relative_path."""

    @abstractmethod
    def delete(self, relative_path: str) -> None:
        """Delete object at relative_path if it exists."""
