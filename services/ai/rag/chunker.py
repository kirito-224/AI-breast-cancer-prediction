"""Deterministic paragraph-aware text chunking."""

import re


def chunk_documents(documents: list[dict], max_chars: int = 700, overlap: int = 80) -> list[dict]:
    if max_chars < 100 or overlap < 0 or overlap >= max_chars:
        raise ValueError("Invalid chunking limits.")
    chunks = []
    for doc in documents:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n|(?<=[.!?])\s+", doc["content"]) if p.strip()]
        sentences = []
        for paragraph in paragraphs:
            if len(paragraph) > max_chars:
                sentences.extend(paragraph[i:i + max_chars] for i in range(0, len(paragraph), max_chars))
            else:
                sentences.append(paragraph)
        current = ""
        index = 0
        for paragraph in sentences:
            candidate = f"{current} {paragraph}".strip()
            if current and len(candidate) > max_chars:
                chunks.append(_make_chunk(doc, index, current))
                index += 1
                prefix = current[-overlap:] if overlap else ""
                current = (prefix + " " + paragraph).strip()
                if len(current) > max_chars:
                    current = paragraph[:max_chars]
            else:
                current = candidate
        if current:
            chunks.append(_make_chunk(doc, index, current[:max_chars]))
    return chunks


def _make_chunk(doc: dict, index: int, text: str) -> dict:
    return {"chunk_id": f"{doc['id']}:{index}", "source_id": doc["id"], "title": doc["title"], "organization": doc["organization"], "url": doc["url"], "text": text}
