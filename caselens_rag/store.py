"""Vector store: faiss.IndexFlatIP over normalised vectors, chunk metadata in chunks.jsonl.

The store knows nothing about levels or cases. Filtering is done in retrieve.py, in code.
"""
from __future__ import annotations

import json
from pathlib import Path

import os

# torch and faiss each bundle a libomp on macOS; loading both aborts with "OMP: Error #15" unless this is set.
# faiss is then limited to one thread (the corpus is a few hundred vectors), which avoids two runtimes
# running parallel regions at the same time.
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import numpy as np  # noqa: E402

try:  # torch loads its OpenMP runtime first, then faiss
    import torch  # noqa: F401
except ImportError:  # the fake embedder in tests does not need torch
    pass
import faiss  # noqa: E402

faiss.omp_set_num_threads(1)


class VectorStore:
    def __init__(self, dim: int):
        self.dim = dim
        self.index = faiss.IndexFlatIP(dim)
        self.chunks: list[dict] = []

    def add(self, vectors: np.ndarray, chunks: list[dict]) -> None:
        vectors = np.ascontiguousarray(vectors, dtype=np.float32)
        if vectors.ndim != 2 or vectors.shape[1] != self.dim or len(vectors) != len(chunks):
            raise ValueError("vectors and chunks do not match")
        self.index.add(vectors)
        self.chunks.extend(chunks)

    def __len__(self) -> int:
        return len(self.chunks)

    def search_all(self, query_vec: np.ndarray) -> list[tuple[float, dict]]:
        """All chunks ranked by cosine score. The corpus is small (hundreds of chunks), so ranking everything
        lets the caller filter first and cut to top_k afterwards, without losing results to a pre-cut."""
        if not self.chunks:
            return []
        q = np.ascontiguousarray(query_vec, dtype=np.float32).reshape(1, -1)
        scores, ids = self.index.search(q, len(self.chunks))
        return [(float(s), self.chunks[i]) for s, i in zip(scores[0], ids[0]) if i >= 0]

    def save(self, directory: Path, model_name: str) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self.index, str(directory / "index.faiss"))
        with open(directory / "chunks.jsonl", "w", encoding="utf-8") as f:
            for c in self.chunks:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
        info = {"model": model_name, "dim": self.dim, "n_chunks": len(self.chunks), "backend": "faiss.IndexFlatIP"}
        (directory / "index_info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, directory: Path) -> "VectorStore":
        info = json.loads((directory / "index_info.json").read_text(encoding="utf-8"))
        s = cls(info["dim"])
        s.index = faiss.read_index(str(directory / "index.faiss"))
        lines = (directory / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
        s.chunks = [json.loads(line) for line in lines if line.strip()]
        if s.index.ntotal != len(s.chunks):
            raise ValueError("index and chunks.jsonl differ in size")
        return s
