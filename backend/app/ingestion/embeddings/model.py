import hashlib
import math
from typing import Protocol


class EmbeddingProvider(Protocol):
    """Protocol for text embedding providers."""

    model_name: str
    dimension: int

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Return L2-normalized embedding vectors for a batch of texts."""


class BgeM3EmbeddingProvider:
    """Lazy-loading BGE-M3 embedding provider via sentence-transformers."""

    model_name: str = "BAAI/bge-m3"
    dimension: int = 1024

    def __init__(self, model_name: str = "BAAI/bge-m3") -> None:
        self.model_name = model_name
        self._model = None

    def _get_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._get_model()
        vectors = model.encode(texts, normalize_embeddings=True)
        return [vec.tolist() for vec in vectors]


class DeterministicHashEmbeddingProvider:
    """Fast, offline 1024-dim bag-of-tokens hash embedder for unit tests."""

    model_name: str = "deterministic-hash-1024"
    dimension: int = 1024

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        results: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dimension
            for token in text.lower().split():
                digest = hashlib.sha256(token.encode("utf-8")).digest()
                idx = int.from_bytes(digest[:4], "big") % self.dimension
                sign = 1.0 if digest[4] % 2 == 0 else -1.0
                vec[idx] += sign
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            results.append([v / norm for v in vec])
        return results
