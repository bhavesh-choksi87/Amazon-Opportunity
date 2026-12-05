"""Supplier CSV / Excel import. Headers are matched loosely. Optional quote columns create a quote per row.

Verification status is never imported: every imported supplier starts as a lead, because a spreadsheet column
saying "verified" is not evidence. Contact details are kept only as given in the user's own file.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.integrations.base import ProviderError
from app.integrations.file_import import _norm, _num, _rows_from_bytes

ALIASES: dict[str, list[str]] = {
    "name": ["name", "supplier", "supplier name", "seller", "seller name", "vendor", "vendor name"],
    "company_name": ["company", "company name", "firm", "business name", "legal name"],
    "website": ["website", "web", "site", "url", "listing url", "indiamart url", "profile url", "link"],
    "city": ["city", "location", "town"],
    "state": ["state"],
    "address": ["address", "full address"],
    "categories": ["category", "categories", "products", "product category", "product categories"],
    "contact_person": ["contact person", "contact name", "contact"],
    "phone": ["phone", "mobile", "phone number", "mobile number", "whatsapp"],
    "email": ["email", "e-mail", "email address"],
    "gstin": ["gstin", "gst", "gst number", "gst no", "gstin number"],
    "catalogue_url": ["catalogue", "catalog", "catalogue url", "catalog url"],
    "gst_invoice": ["gst invoice", "invoice", "gst bill"],
    "custom_packaging": ["custom packaging", "packaging"],
    "private_label": ["private label", "private labelling", "white label"],
    "notes": ["notes", "remarks", "comment", "comments"],
    # optional quote
    "asin": ["asin", "product asin"],
    "item_description": ["item", "quoted item", "product name", "item description"],
    "unit_price": ["unit price", "price", "quoted price", "rate", "price per unit"],
    "gst_pct": ["gst %", "gst pct", "gst rate", "tax %"],
    "moq": ["moq", "minimum order", "minimum order quantity"],
    "sample_price": ["sample price", "sample cost"],
    "lead_time_days": ["lead time", "lead time days", "delivery days", "delivery time"],
    "freight_per_unit": ["freight", "freight per unit", "shipping per unit", "delivery cost per unit"],
}
TRUE = {"yes", "y", "true", "1", "available"}
FALSE = {"no", "n", "false", "0", "not available"}


@dataclass
class SupplierRow:
    supplier: dict
    quote: dict | None
    asin: str | None
    line: int


@dataclass
class ParseResult:
    rows: list[SupplierRow] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _bool(v) -> bool | None:
    s = str(v or "").strip().lower()
    return True if s in TRUE else False if s in FALSE else None


def _text(v, n: int) -> str | None:
    s = str(v).strip() if v is not None else ""
    return s[:n] or None


def parse(filename: str, content: bytes) -> ParseResult:
    rows = _rows_from_bytes(filename, content)
    out = ParseResult()
    if not rows:
        out.warnings.append("The file has no data rows.")
        return out
    hmap: dict[str, str] = {}
    headers = list(rows[0].keys())
    for h in headers:
        n = _norm(str(h))
        for f, aliases in ALIASES.items():
            if n in aliases and f not in hmap:
                hmap[f] = h
    if "name" not in hmap and "company_name" not in hmap:
        raise ProviderError("The file needs a supplier name or company name column.")
    if any(_norm(str(h)) in {"verified", "verification", "status", "verification status"} for h in headers):
        out.warnings.append("A verification/status column was ignored: imported suppliers always start as leads. "
                            "Verify them with the checklist.")
    for i, r in enumerate(rows, start=2):
        g = lambda f: r.get(hmap[f]) if f in hmap else None  # noqa: E731
        name = _text(g("name"), 200) or _text(g("company_name"), 200)
        if not name:
            out.warnings.append(f"Row {i}: no supplier name, skipped.")
            continue
        cats = [c.strip()[:120] for c in str(g("categories") or "").replace(";", ",").split(",") if c.strip()]
        sup = {
            "name": name, "company_name": _text(g("company_name"), 200), "website": _text(g("website"), 500),
            "city": _text(g("city"), 80), "state": _text(g("state"), 80), "address": _text(g("address"), 1000),
            "categories": cats, "contact_person": _text(g("contact_person"), 200), "phone": _text(g("phone"), 40),
            "email": _text(g("email"), 200), "gstin": (_text(g("gstin"), 20) or "").upper() or None,
            "catalogue_url": _text(g("catalogue_url"), 500), "gst_invoice": _bool(g("gst_invoice")),
            "custom_packaging": _bool(g("custom_packaging")), "private_label": _bool(g("private_label")),
            "notes": _text(g("notes"), 2000),
        }
        quote = None
        price = _num(g("unit_price"))
        if price is not None and price > 0:
            moq, lead = _num(g("moq")), _num(g("lead_time_days"))
            quote = {"unit_price": price, "gst_pct": _num(g("gst_pct")), "moq": int(moq) if moq else None,
                     "sample_price": _num(g("sample_price")), "lead_time_days": int(lead) if lead is not None else None,
                     "freight_per_unit": _num(g("freight_per_unit")), "item_description": _text(g("item_description"), 500)}
        elif g("unit_price") not in (None, ""):
            out.warnings.append(f"Row {i}: price '{g('unit_price')}' is not a number, quote skipped.")
        out.rows.append(SupplierRow(sup, quote, (_text(g("asin"), 20) or "").upper() or None, i))
    return out
