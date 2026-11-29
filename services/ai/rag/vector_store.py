"""Process-local vector store using cosine similarity."""

from __future__ import annotations

import numpy as np


class LocalVectorStore:
    def __init__(self, chunks: list[dict], vectors: np.ndarray):
        if len(chunks) != len(vectors):
            raise ValueError("Each vector must map to exactly one chunk.")
        self.chunks = tuple(dict(chunk) for chunk in chunks)
        self.vectors = np.asarray(vectors, dtype=float)

    def search(self, query_vector: np.ndarray, top_k: int = 3, minimum_score: float = 0.08) -> list[dict]:
        if top_k < 1:
            return []
        query = np.asarray(query_vector, dtype=float).reshape(-1)
        if query.size != self.vectors.shape[1] or not np.isfinite(query).all():
            return []
        scores = self.vectors @ query
        order = np.argsort(scores)[::-1]
        return [dict(self.chunks[i], score=float(scores[i])) for i in order[:top_k] if float(scores[i]) >= minimum_score]
