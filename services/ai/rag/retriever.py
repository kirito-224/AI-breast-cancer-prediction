"""Local source ingestion and semantic retrieval."""

from pathlib import Path

from services.ai.rag.chunker import chunk_documents
from services.ai.rag.document_loader import load_documents
from services.ai.rag.embeddings import LocalSemanticEmbedder
from services.ai.rag.vector_store import LocalVectorStore


class EducationalRetriever:
    def __init__(self, sources_path: str | Path):
        docs = load_documents(sources_path)
        self.chunks = chunk_documents(docs)
        self.embedder = LocalSemanticEmbedder()
        self.store = LocalVectorStore(self.chunks, self.embedder.fit_transform([c["text"] for c in self.chunks]))

    def retrieve(self, query: str, top_k: int = 3) -> list[dict]:
        if not isinstance(query, str) or not query.strip():
            return []
        vector = self.embedder.transform([query])[0]
        return self.store.search(vector, top_k=top_k)
