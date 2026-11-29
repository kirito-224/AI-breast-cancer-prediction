"""Load reviewed, locally stored educational source notes with source metadata."""

from __future__ import annotations

import json
from html.parser import HTMLParser
from pathlib import Path

ALLOWED_DOMAINS = {"cancer.gov", "www.cancer.gov", "cancer.org", "www.cancer.org", "who.int", "www.who.int"}


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        text = data.strip()
        if text:
            self.parts.append(text)


def extract_text(content: str, content_type: str = "text/plain") -> str:
    if content_type == "text/html":
        parser = _TextExtractor()
        parser.feed(content)
        return " ".join(parser.parts)
    return " ".join(content.split())


def load_documents(path: str | Path) -> list[dict]:
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError("Educational source index must be a JSON list.")
    documents = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"id", "title", "organization", "url", "content", "review_date"}:
            raise ValueError("Educational source metadata is malformed.")
        if not all(isinstance(row[key], str) and row[key].strip() for key in row):
            raise ValueError("Educational source fields must be non-empty strings.")
        from urllib.parse import urlparse
        parsed = urlparse(row["url"])
        if parsed.scheme != "https" or parsed.hostname not in ALLOWED_DOMAINS or parsed.query or parsed.fragment:
            raise ValueError("Educational source URL is not on the approved host allowlist.")
        if row["id"] in seen:
            raise ValueError("Educational source IDs must be unique.")
        seen.add(row["id"])
        item = dict(row)
        item["content"] = extract_text(item["content"])
        documents.append(item)
    return documents
