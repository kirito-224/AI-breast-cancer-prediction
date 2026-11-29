"""Local latent-semantic-analysis vector embeddings built with scikit-learn."""

from __future__ import annotations

import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize


class LocalSemanticEmbedder:
    """TF-IDF with a local LSA projection; no API calls or model downloads."""

    def __init__(self):
        self.vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
        self.svd = None
        self._fit = False

    def fit_transform(self, texts: list[str]) -> np.ndarray:
        matrix = self.vectorizer.fit_transform(texts)
        # LSA learns low-rank semantic co-occurrence vectors. Tiny corpora remain
        # as normalized TF-IDF vectors rather than failing SVD dimensionality.
        components = min(64, matrix.shape[0] - 1, matrix.shape[1] - 1)
        if components >= 2:
            self.svd = TruncatedSVD(n_components=components, random_state=42)
            matrix = self.svd.fit_transform(matrix)
        self._fit = True
        return normalize(np.asarray(matrix, dtype=float))

    def transform(self, texts: list[str]) -> np.ndarray:
        if not self._fit:
            raise ValueError("Embedder must be fitted first.")
        matrix = self.vectorizer.transform(texts)
        if self.svd is not None:
            matrix = self.svd.transform(matrix)
        return normalize(np.asarray(matrix, dtype=float))
