from __future__ import annotations

import csv
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Document

FIELDS = ["url", "title", "published", "category", "summary", "entities", "source", "first_seen"]


def _safe(value) -> str:
    s = "" if value is None else str(value)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def rows(session: Session) -> list[dict]:
    docs = session.scalars(select(Document).order_by(Document.id)).all()
    return [{
        "url": d.url, "title": d.title, "published": d.published.isoformat() if d.published else None,
        "category": d.category, "summary": d.summary, "entities": d.entities or [],
        "source": d.source, "first_seen": d.first_seen.isoformat(),
    } for d in docs]


def write_csv(data: list[dict], path: Path) -> None:
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for r in data:
            w.writerow({k: _safe("; ".join(r[k]) if k == "entities" else r[k]) for k in FIELDS})


def export_all(session: Session, out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    data = rows(session)
    write_csv(data, out_dir / "documents.csv")
    (out_dir / "documents.json").write_text(json.dumps(data, indent=2))
    return len(data)
