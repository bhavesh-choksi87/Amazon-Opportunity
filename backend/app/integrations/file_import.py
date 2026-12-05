"""Manual CSV / Excel import (e.g. exports from Product Opportunity Explorer or your own research).

Header names are matched loosely, so files exported from different tools can be imported.
Rows are stored as observations from the file the user supplied ("csv_import").
"""
from __future__ import annotations

import csv
import io
from decimal import Decimal, InvalidOperation

from app.integrations.base import ProductRecord, ProviderError

COLUMN_ALIASES: dict[str, list[str]] = {
    "asin": ["asin", "product asin"],
    "title": ["title", "product name", "name", "product title", "product"],
    "url": ["url", "amazon url", "link", "product url"],
    "category": ["category", "main category", "niche"],
    "subcategory": ["subcategory", "sub category", "sub-category"],
    "image_url": ["image", "image url", "main image"],
    "brand": ["brand"],
    "current_price": ["price", "current price", "selling price", "price (inr)", "avg price", "average price"],
    "sales_rank": ["bsr", "sales rank", "best seller rank", "rank"],
    "review_count": ["reviews", "review count", "ratings count", "number of reviews"],
    "rating": ["rating", "star rating", "average rating"],
    "offer_count": ["offers", "offer count", "sellers", "number of sellers"],
    "estimated_monthly_demand": ["monthly units", "units sold", "monthly sales", "search volume units", "est. monthly units"],
    "demand_source": ["demand source"],
    "weight_grams": ["weight (g)", "weight grams", "weight"],
}


def _norm(s: str) -> str:
    return " ".join(s.strip().lower().replace("_", " ").split())


def _num(value) -> Decimal | None:
    if value is None:
        return None
    s = str(value).strip().replace(",", "").replace("₹", "").replace("Rs.", "").replace("INR", "").strip()
    if not s or s in {"-", "N/A", "n/a"}:
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _rows_from_bytes(filename: str, content: bytes) -> list[dict[str, object]]:
    name = filename.lower()
    if name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return []
        headers = [str(h or "") for h in rows[0]]
        return [dict(zip(headers, r)) for r in rows[1:] if any(c is not None for c in r)]
    if name.endswith(".csv"):
        text = content.decode("utf-8-sig", errors="replace")
        return list(csv.DictReader(io.StringIO(text)))
    raise ProviderError("Unsupported file type: upload a .csv or .xlsx file")


def parse_file(filename: str, content: bytes) -> tuple[list[ProductRecord], list[str]]:
    rows = _rows_from_bytes(filename, content)
    if not rows:
        return [], ["The file has no data rows."]

    header_map: dict[str, str] = {}
    for header in rows[0].keys():
        n = _norm(str(header))
        for field_name, aliases in COLUMN_ALIASES.items():
            if n in aliases and field_name not in header_map:
                header_map[field_name] = header
    if "asin" not in header_map or "title" not in header_map:
        raise ProviderError("The file needs at least an ASIN column and a product title/name column.")

    records: list[ProductRecord] = []
    warnings: list[str] = []
    for i, row in enumerate(rows, start=2):
        get = lambda f: row.get(header_map[f]) if f in header_map else None  # noqa: E731
        asin = str(get("asin") or "").strip().upper()
        title = str(get("title") or "").strip()
        if not asin or not title:
            warnings.append(f"Row {i}: skipped (missing ASIN or title)")
            continue
        price, rank, reviews = _num(get("current_price")), _num(get("sales_rank")), _num(get("review_count"))
        rating, offers, demand, weight = _num(get("rating")), _num(get("offer_count")), _num(get("estimated_monthly_demand")), _num(get("weight_grams"))
        has_core = price is not None and rank is not None and reviews is not None
        records.append(
            ProductRecord(
                asin=asin,
                title=title,
                url=str(get("url")).strip() if get("url") else f"https://www.amazon.in/dp/{asin}",
                category=str(get("category")).strip() if get("category") else None,
                subcategory=str(get("subcategory")).strip() if get("subcategory") else None,
                image_url=str(get("image_url")).strip() if get("image_url") else None,
                brand=str(get("brand")).strip() if get("brand") else None,
                current_price=price.quantize(Decimal("0.01")) if price is not None else None,
                sales_rank=int(rank) if rank is not None else None,
                review_count=int(reviews) if reviews is not None else None,
                rating=rating.quantize(Decimal("0.01")) if rating is not None else None,
                offer_count=int(offers) if offers is not None else None,
                estimated_monthly_demand=int(demand) if demand is not None else None,
                demand_source=(str(get("demand_source")) if get("demand_source") else "imported file") if demand is not None else None,
                weight_grams=int(weight) if weight is not None else None,
                data_confidence="medium" if has_core else "low",
            )
        )
    return records, warnings
