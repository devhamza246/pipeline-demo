from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date

from .parsers import RawDocument


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\x00", "")).strip()  # Postgres text cannot hold NUL


def content_hash(title: str, body: str) -> str:
    return hashlib.sha256(f"{_norm(title)}\n{_norm(body)}".encode()).hexdigest()


@dataclass
class CleanDocument:
    url: str
    title: str
    published: date | None
    body: str
    content_hash: str


def clean_document(raw: RawDocument) -> CleanDocument:
    try:
        published = date.fromisoformat(raw.published[:10]) if raw.published else None
    except ValueError:
        published = None
    title, body = _norm(raw.title), _norm(raw.body)
    return CleanDocument(raw.url, title, published, body, content_hash(title, body))
