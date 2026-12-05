"""Import search-interest data from a Google Trends CSV export (trends.google.com → Download).

We do not scrape Google Trends. You download the CSV yourself and import it; values are Google's
relative 0-100 interest index, not search volumes.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.base import ProviderError
from app.models import SearchTrendPoint

HEADER_FIRST = ("week", "day", "month", "time")
COL = re.compile(r"^(?P<kw>.+?):\s*\((?P<geo>[^)]+)\)\s*$")


def _parse_date(s: str) -> datetime:
    s = s.strip()
    for fmt in ("%Y-%m-%d", "%Y-%m", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError as exc:
        raise ProviderError(f"Unrecognised date '{s}'") from exc


def parse_trends_csv(content: bytes) -> dict[tuple[str, str], list[tuple[datetime, int]]]:
    text = content.decode("utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(text)))
    start = next((i for i, r in enumerate(rows) if r and r[0].strip().lower() in HEADER_FIRST), None)
    if start is None:
        raise ProviderError("This doesn't look like a Google Trends export: no Week/Day/Month/Time column found.")
    header = rows[start]
    series: dict[tuple[str, str], list[tuple[datetime, int]]] = {}
    cols = []
    for h in header[1:]:
        m = COL.match(h.strip())
        kw, geo = (m.group("kw"), m.group("geo")) if m else (h.strip(), "Unknown")
        cols.append((kw.strip().lower(), geo.strip()))
    for r in rows[start + 1:]:
        if not r or not r[0].strip():
            continue
        at = _parse_date(r[0])
        for (kw, geo), raw in zip(cols, r[1:]):
            raw = raw.strip()
            if not raw:
                continue
            value = 0 if raw.startswith("<") else int(float(raw))
            series.setdefault((kw, geo), []).append((at, value))
    if not series:
        raise ProviderError("No data rows found in the file.")
    return series


def import_trends(db: Session, content: bytes) -> dict[str, int]:
    series = parse_trends_csv(content)
    counts = {}
    for (kw, geo), points in series.items():
        existing = {
            r.period_start: r for r in db.scalars(select(SearchTrendPoint).where(
                SearchTrendPoint.keyword == kw, SearchTrendPoint.geo == geo, SearchTrendPoint.source == "google_trends_csv"))
        }
        for at, v in points:
            row = existing.get(at)
            if row:
                row.value = v  # Google rescales each export; latest import wins
            else:
                db.add(SearchTrendPoint(keyword=kw, geo=geo, period_start=at, value=v, source="google_trends_csv"))
        counts[f"{kw} ({geo})"] = len(points)
    db.commit()
    return counts
