"""Local multilingual embeddings (free, runs on the machine): intfloat/multilingual-e5-small.

E5 models need the 'query: ' and 'passage: ' prefixes. Vectors are L2-normalised so inner product = cosine.
Tests use FakeEmbedder (same interface, no download).
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

import numpy as np

from caselens_config import get_settings

MODEL_NAME = get_settings().embedding_model


def resolve_model(model_name: str | None = None, settings=None) -> str:
    """Model name or path to load. With the s3 backend the synced snapshot in the model cache is used and the
    HuggingFace hub is switched to offline mode, so nothing is downloaded and no network call is made."""
    s = settings or get_settings()
    name = model_name or s.embedding_model
    if s.storage_backend != "s3":
        return name
    local = Path(name) if Path(name).is_dir() else s.model_cache_dir / name.rsplit("/", 1)[-1]
    if not (local / "config.json").is_file():
        raise FileNotFoundError(f"embedding model not found in the cache: {local} (run python -m caselens_storage.sync)")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    return str(local)


class E5Embedder:
    def __init__(self, model_name: str = MODEL_NAME):
        path = resolve_model(model_name)      # sets the offline flags before the library is imported
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self.model = SentenceTransformer(path, device="cpu")
        get_dim = getattr(self.model, "get_embedding_dimension", None) or self.model.get_sentence_embedding_dimension
        self.dim = int(get_dim())

    def _enc(self, texts: list[str]) -> np.ndarray:
        v = self.model.encode(texts, normalize_embeddings=True, batch_size=16, show_progress_bar=False)
        return np.asarray(v, dtype=np.float32)

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        return self._enc([f"passage: {t}" for t in texts])

    def embed_query(self, text: str) -> np.ndarray:
        return self._enc([f"query: {text}"])[0]


class FakeEmbedder:
    """Deterministic hashed bag of words and trigrams. For tests only."""

    model_name = "fake-hash"

    def __init__(self, dim: int = 256):
        self.dim = dim

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        for tok in re.findall(r"\w+", text.lower()):
            for t in {tok, *(tok[i:i + 3] for i in range(max(1, len(tok) - 2)))}:
                v[int(hashlib.md5(t.encode()).hexdigest(), 16) % self.dim] += 1.0
        n = np.linalg.norm(v)
        return v / n if n else v

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        return np.stack([self._vec(t) for t in texts]).astype(np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self._vec(text)
