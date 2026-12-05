"""Review intelligence: import review files the user supplies, and group them into themes with Claude.

Claude only decides which reviews belong to which theme and suggests improvements. Our code then:
* keeps only review IDs that really exist in that group,
* computes every count and percentage itself,
* checks each quoted excerpt is word-for-word in the review (otherwise shows the review's own opening words).
"""
from __future__ import annotations

import csv
import io
import re
import statistics
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.integrations.base import ProviderError
from app.models import AIRun, Product, Review, ReviewDataset
from app.services.ai import AIError, ask_structured

ALIASES = {
    "rating": ["rating", "stars", "star rating", "review rating", "score", "overall rating"],
    "title": ["title", "review title", "headline", "summary"],
    "body": ["body", "review", "review text", "text", "content", "comment", "review body", "review content", "description"],
    "review_date": ["date", "review date", "reviewed on", "created at", "time"],
    "verified": ["verified", "verified purchase", "is verified"],
}
MAX_BODY_CHARS = 1500
CATEGORIES = ["complaint", "praise", "defect", "material", "packaging", "size", "durability", "installation",
              "missing_feature", "unmet_need", "value", "other"]


def _norm(s: str) -> str:
    return " ".join(str(s).strip().lower().replace("_", " ").split())


def _rows(filename: str, content: bytes) -> list[dict]:
    name = filename.lower()
    if name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        ws = load_workbook(io.BytesIO(content), read_only=True, data_only=True).active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return []
        headers = [str(h or "") for h in rows[0]]
        return [dict(zip(headers, r)) for r in rows[1:] if any(c is not None for c in r)]
    if name.endswith((".csv", ".txt")):
        text = content.decode("utf-8-sig", errors="replace")
        return list(csv.DictReader(io.StringIO(text)))
    raise ProviderError("Upload a .csv or .xlsx file")


def _rating(v) -> int | None:
    if v is None or str(v).strip() == "":
        return None
    m = re.search(r"\d+(\.\d+)?", str(v))
    if not m:
        return None
    x = round(float(m.group()))
    return x if 1 <= x <= 5 else None


def _date(v) -> datetime | None:
    if v is None or str(v).strip() == "":
        return None
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    s = str(v).strip()
    s = re.sub(r"^Reviewed in India on\s+", "", s, flags=re.I)
    try:
        d = datetime.fromisoformat(s)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _bool(v) -> bool | None:
    if v is None or str(v).strip() == "":
        return None
    return _norm(v) in {"yes", "true", "1", "y", "verified", "verified purchase"}


def parse_reviews(filename: str, content: bytes) -> list[dict]:
    rows = _rows(filename, content)
    if not rows:
        raise ProviderError("The file has no rows")
    headers = {_norm(h): h for h in rows[0].keys() if h}
    col = {}
    for field, names in ALIASES.items():
        for n in names:
            if n in headers:
                col[field] = headers[n]
                break
    if "body" not in col:
        raise ProviderError("No review text column found. Name it 'review', 'review text', 'body' or 'text'.")
    out = []
    for r in rows:
        body = str(r.get(col["body"]) or "").strip()
        if not body:
            continue
        out.append({
            "rating": _rating(r.get(col["rating"])) if "rating" in col else None,
            "title": (str(r.get(col["title"]) or "").strip() or None) if "title" in col else None,
            "body": body,
            "review_date": _date(r.get(col["review_date"])) if "review_date" in col else None,
            "verified": _bool(r.get(col["verified"])) if "verified" in col else None,
        })
    if not out:
        raise ProviderError("No rows with review text")
    return out


def create_dataset(db: Session, *, filename: str, content: bytes, name: str, source: str,
                   source_date: datetime | None, product_id: int | None, user_id: str) -> ReviewDataset:
    if product_id is not None and db.get(Product, product_id) is None:
        raise ProviderError("Product not found")
    parsed = parse_reviews(filename, content)
    ratings = [r["rating"] for r in parsed if r["rating"] is not None]
    dates = [r["review_date"] for r in parsed if r["review_date"] is not None]
    ds = ReviewDataset(
        product_id=product_id, name=name, source=source, source_date=source_date, filename=filename, uploaded_by=user_id,
        review_count=len(parsed), positive_count=sum(1 for x in ratings if x >= 4),
        critical_count=sum(1 for x in ratings if x <= 3), unrated_count=len(parsed) - len(ratings),
        avg_rating=round(statistics.mean(ratings), 2) if ratings else None,
        first_review_at=min(dates) if dates else None, last_review_at=max(dates) if dates else None,
    )
    ds.reviews = [Review(**r) for r in parsed]
    db.add(ds)
    db.commit()
    db.refresh(ds)
    return ds


# ---------- Claude analysis ----------

class ExcerptOut(BaseModel):
    review_id: int
    quote: str = Field(description="A short phrase copied word-for-word from that review (max ~25 words)")


class ThemeOut(BaseModel):
    title: str = Field(description="Short plain-English name, e.g. 'Lid cracks within weeks'")
    category: Literal["complaint", "praise", "defect", "material", "packaging", "size", "durability", "installation",
                      "missing_feature", "unmet_need", "value", "other"]
    description: str
    review_ids: list[int] = Field(description="IDs of EVERY review in this group that clearly mentions this theme")
    excerpts: list[ExcerptOut] = Field(description="2-3 supporting quotes")
    suggested_improvement: str = Field(description="What a new seller should change or keep in their version")
    commercial_advantage: str = Field(description="How that would help sell: listing claim, fewer returns, higher price, etc.")


class GroupAnalysisOut(BaseModel):
    themes: list[ThemeOut]
    summary: str = Field(description="2-3 sentences on what this group of reviews says overall")


SYSTEM = (
    "You analyse Amazon.in customer reviews for a first-time seller in India who wants to source and sell an improved "
    "version of a product. Work only from the reviews given. Never invent reviews, quotes, numbers or facts. "
    "Quotes must be copied exactly from the review with that ID. Write in simple, plain English. "
    "If the reviews are too few or too vague for a theme, leave it out rather than guessing."
)


def _review_lines(reviews: list[Review]) -> str:
    out = []
    for r in reviews:
        stars = f"{r.rating}★" if r.rating else "no rating"
        body = r.body if len(r.body) <= MAX_BODY_CHARS else r.body[:MAX_BODY_CHARS] + " …[shortened]"
        title = f"{r.title} — " if r.title else ""
        out.append(f"[{r.id}] ({stars}) {title}{body}")
    return "\n".join(out)


def _sample(reviews: list[Review], limit: int) -> list[Review]:
    if len(reviews) <= limit:
        return reviews
    # most recent first when dates exist, otherwise file order
    dated = sorted(reviews, key=lambda r: (r.review_date is None, -(r.review_date.timestamp() if r.review_date else 0)))
    return dated[:limit]


def _verify_theme(t: ThemeOut, by_id: dict[int, Review], group_size: int) -> dict | None:
    ids = sorted({i for i in t.review_ids if i in by_id})
    if not ids:
        return None
    excerpts = []
    for e in t.excerpts:
        r = by_id.get(e.review_id)
        if r is None:
            continue
        q = e.quote.strip().strip('"“”')
        hay = f"{r.title or ''} {r.body}"
        if q and q.lower() in hay.lower():
            excerpts.append({"review_id": r.id, "quote": q, "rating": r.rating, "verified_quote": True})
        else:
            excerpts.append({"review_id": r.id, "quote": r.body[:160] + ("…" if len(r.body) > 160 else ""),
                             "rating": r.rating, "verified_quote": False})
        if r.id not in ids:
            ids.append(r.id)
    if not excerpts:
        r = by_id[ids[0]]
        excerpts.append({"review_id": r.id, "quote": r.body[:160] + ("…" if len(r.body) > 160 else ""), "rating": r.rating, "verified_quote": False})
    return {
        "title": t.title, "category": t.category, "description": t.description,
        "review_ids": ids, "count": len(ids), "share_pct": round(100 * len(ids) / group_size, 1) if group_size else 0,
        "excerpts": excerpts[:3], "suggested_improvement": t.suggested_improvement,
        "commercial_advantage": t.commercial_advantage,
    }


GROUPS = {
    "critical": ("1-3 star and unrated reviews", "complaints, defects and unmet needs",
                 "Group the COMPLAINTS: defects, material, packaging, size, durability, installation problems, missing "
                 "features and unmet needs. Ignore praise in this group."),
    "positive": ("4-5 star and unrated reviews", "praised features",
                 "Group what customers PRAISE and value (use category 'praise', 'material', 'size', 'value' etc.). "
                 "Also note any mild complaints or wishes inside positive reviews as 'unmet_need' or 'missing_feature'."),
}


def analyse_dataset(db: Session, ds: ReviewDataset, user_id: str) -> AIRun:
    settings = get_settings()
    limit = settings.ai_max_reviews_per_group
    groups = {
        "critical": [r for r in ds.reviews if r.rating is None or r.rating <= 3],
        "positive": [r for r in ds.reviews if r.rating is None or r.rating >= 4],
    }
    product = db.get(Product, ds.product_id) if ds.product_id else None
    simulated = bool(product and product.is_simulated)
    context = f"Product: {product.title}\n" if product else ""
    output: dict = {"groups": {}, "notes": []}
    facts = {"dataset_id": ds.id, "dataset_name": ds.name, "source": ds.source,
             "source_date": ds.source_date.isoformat() if ds.source_date else None, "groups": {}}
    in_tok = out_tok = 0
    model = settings.ai_model
    run = AIRun(kind="review_analysis", dataset_id=ds.id, product_id=ds.product_id, user_id=user_id, model=model,
                used_simulated_data=simulated)
    try:
        for key, reviews in groups.items():
            label, what, instruction = GROUPS[key]
            sent = _sample(reviews, limit)
            facts["groups"][key] = {"total": len(reviews), "sent": len(sent), "review_ids": [r.id for r in sent]}
            if not sent:
                output["groups"][key] = {"total": 0, "analysed": 0, "themes": [], "summary": f"No {label}."}
                continue
            if len(sent) < len(reviews):
                output["notes"].append(f"{label.capitalize()}: analysed the {len(sent)} most recent of {len(reviews)}.")
            prompt = (f"{context}These are {len(sent)} {label} from a review file the seller uploaded "
                      f"(source: {ds.source}).\n{instruction}\n"
                      "List up to 8 themes, most common first. For each theme list the IDs of every review that "
                      "mentions it.\n\nREVIEWS:\n" + _review_lines(sent))
            res = ask_structured(SYSTEM, prompt, GroupAnalysisOut)
            model = res.model
            in_tok += res.input_tokens or 0
            out_tok += res.output_tokens or 0
            by_id = {r.id: r for r in sent}
            themes = [v for t in res.parsed.themes if (v := _verify_theme(t, by_id, len(sent)))]
            themes.sort(key=lambda t: -t["count"])
            output["groups"][key] = {"total": len(reviews), "analysed": len(sent), "themes": themes, "summary": res.parsed.summary}
    except AIError as e:
        run.status, run.error = "failed", str(e)
    run.model, run.facts, run.output, run.input_tokens, run.output_tokens = model, facts, output, in_tok or None, out_tok or None
    db.add(run)
    db.commit()
    db.refresh(run)
    return run
