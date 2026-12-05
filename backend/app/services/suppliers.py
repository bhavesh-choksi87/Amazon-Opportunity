"""Phase 6: Indian supplier research.

Rules from the brief, enforced here:
  * Never invent supplier contact details, prices or verification statuses. Everything stored was typed, imported or
    saved from a search result by the user. Simulated demo suppliers are flagged `is_simulated` and carry no contacts.
  * Clearly separate potential leads from verified suppliers: a supplier only becomes "verified" when every required
    step of the verification checklist has been ticked by the user.
  * No scraping: directory searches open in the user's own browser; the optional web search uses an authorised API.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import quote_plus

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Product, Supplier, SupplierQuote

# Manufacturing hubs the brief asks to focus on (Mumbai first: the seller is based there)
HUBS = ["Mumbai", "Thane", "Navi Mumbai", "Pune", "Ahmedabad", "Surat", "Rajkot", "Delhi", "Jaipur", "Bengaluru", "Chennai"]


@dataclass(frozen=True)
class Step:
    key: str
    label: str
    how: str
    required: bool = True


VERIFICATION_STEPS: list[Step] = [
    Step("gstin_checked", "GSTIN is active and matches the company",
         "Search the GSTIN on the GST portal (Search Taxpayer). It should be Active, and the legal or trade name and "
         "state should match what the supplier told you."),
    Step("address_confirmed", "Business address confirmed",
         "Match the address on the GST portal with a map listing, a video call of the unit, or a visit."),
    Step("spoke_directly", "Price and MOQ confirmed in writing",
         "Speak to them by phone or video and get the price, MOQ and delivery time in writing (WhatsApp or email)."),
    Step("gst_invoice_confirmed", "Will issue a GST tax invoice",
         "Needed to claim input tax credit and to keep proper books. Ask for a sample invoice format."),
    Step("sample_received", "Sample received and quality checked",
         "Order a sample and check finish, size, packing and defects against the Amazon listing you want to beat."),
    Step("references_checked", "Ratings or references checked",
         "Directory ratings and reviews, years in business, or other buyers who can vouch for them.", required=False),
    Step("trial_order", "Small trial order delivered on time",
         "Optional: a small first order delivered as promised, before you place a full order.", required=False),
]
STEP_KEYS = {s.key for s in VERIFICATION_STEPS}
REQUIRED_STEPS = [s.key for s in VERIFICATION_STEPS if s.required]

GST_STATE_CODES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura", "17": "Meghalaya",
    "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka",
    "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
    "97": "Other Territory",
}
_GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_B36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def check_gstin(gstin: str | None) -> dict | None:
    """Offline format and check-digit test. It catches typos; it does NOT prove the GSTIN is active or belongs to
    this supplier. That needs the GST portal (verification step 'gstin_checked')."""
    if not gstin:
        return None
    g = gstin.strip().upper()
    if not _GSTIN_RE.match(g):
        return {"gstin": g, "valid_format": False, "state": None,
                "message": "Not a valid GSTIN format (15 characters: 2-digit state code, PAN, entity number, Z, check digit)."}
    total = 0
    for i, ch in enumerate(g[:14]):
        product = _B36.index(ch) * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    expected = _B36[(36 - total % 36) % 36]
    state = GST_STATE_CODES.get(g[:2])
    if expected != g[14]:
        return {"gstin": g, "valid_format": False, "state": state,
                "message": "The check digit does not match: there is probably a typo in this GSTIN."}
    return {"gstin": g, "valid_format": True, "state": state, "pan": g[2:12],
            "message": f"Format and check digit are valid{f' (registered in {state})' if state else ''}. "
                       "Still check on the GST portal that it is Active and matches the company."}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def verification_view(s: Supplier) -> list[dict]:
    v = s.verification or {}
    return [{"key": st.key, "label": st.label, "how": st.how, "required": st.required,
             "done": bool(v.get(st.key, {}).get("done")), "at": v.get(st.key, {}).get("at"),
             "by": v.get(st.key, {}).get("by"), "note": v.get(st.key, {}).get("note")} for st in VERIFICATION_STEPS]


def missing_required(s: Supplier) -> list[str]:
    v = s.verification or {}
    return [k for k in REQUIRED_STEPS if not v.get(k, {}).get("done")]


def derive_status(s: Supplier) -> str:
    """verified only when every required step is done; rejected sticks until the user changes it."""
    if s.status == "rejected":
        return "rejected"
    if not missing_required(s):
        return "verified"
    if s.last_contacted_at or any(x.get("done") for x in (s.verification or {}).values()):
        return "contacted"
    return "lead"


def set_step(s: Supplier, key: str, done: bool, note: str | None, user: str) -> None:
    if key not in STEP_KEYS:
        raise ValueError(f"Unknown verification step: {key}")
    if key == "gstin_checked" and done:
        chk = check_gstin(s.gstin)
        if not chk or not chk["valid_format"]:
            raise ValueError("Enter a valid GSTIN for this supplier before ticking this step.")
    v = dict(s.verification or {})
    v[key] = {"done": done, "at": now_utc().isoformat(), "by": user, "note": (note or "").strip() or None}
    s.verification = v
    if key == "gst_invoice_confirmed" and done:
        s.gst_invoice = True
    apply_status(s)


def apply_status(s: Supplier) -> None:
    new = derive_status(s)
    if new == "verified" and s.status != "verified":
        s.verified_at = now_utc()
    if new != "verified":
        s.verified_at = None
    s.status = new


# ---------------- Quote comparison ----------------

CRITERIA = [
    ("price", "Price"), ("moq", "MOQ"), ("quality", "Quality"), ("communication", "Communication"),
    ("delivery", "Delivery time"), ("invoice", "GST invoice"), ("packaging", "Packaging options"), ("reliability", "Reliability"),
]


def _f(x) -> float | None:
    return None if x is None else float(x)


def _lin(v: float, best: float, worst: float) -> float:
    """10 at `best`, 0 at `worst`, straight line between (works whichever way round)."""
    if best == worst:
        return 10.0
    t = (v - worst) / (best - worst)
    return round(max(0.0, min(1.0, t)) * 10, 1)


def landed_unit(q: SupplierQuote) -> float:
    return round(float(q.unit_price) + float(q.freight_per_unit or 0), 2)


def quote_row(q: SupplierQuote, price: float | None, budget: float, margin: dict | None, now: datetime) -> dict:
    s = q.supplier
    landed = landed_unit(q)
    gst = float(q.gst_pct) if q.gst_pct is not None else None
    landed_gst = round(float(q.unit_price) * (1 + (gst if gst is not None else 18) / 100) + float(q.freight_per_unit or 0), 2)
    moq_cash = round(q.moq * landed_gst, 0) if q.moq else None
    expired = q.valid_until is not None and q.valid_until < now
    return {
        "quote_id": q.id, "supplier_id": s.id, "supplier_name": s.name, "company_name": s.company_name, "city": s.city,
        "supplier_status": s.status, "is_simulated": q.is_simulated or s.is_simulated,
        "unit_price": float(q.unit_price), "gst_pct": gst, "freight_per_unit": _f(q.freight_per_unit),
        "landed_unit": landed, "landed_unit_incl_gst": landed_gst, "moq": q.moq, "moq_cash": moq_cash,
        "moq_budget_pct": round(100 * moq_cash / budget, 1) if moq_cash and budget else None,
        "sample_price": _f(q.sample_price), "lead_time_days": q.lead_time_days,
        "gst_invoice": q.gst_invoice if q.gst_invoice is not None else s.gst_invoice,
        "custom_packaging": q.custom_packaging if q.custom_packaging is not None else s.custom_packaging,
        "private_label": s.private_label, "packaging_notes": q.packaging_notes,
        "quality_rating": s.quality_rating, "communication_rating": s.communication_rating, "reliability_rating": s.reliability_rating,
        "sourcing_pct": round(100 * landed / price, 1) if price else None,
        "quoted_at": q.quoted_at, "valid_until": q.valid_until, "expired": expired, "quote_source": q.quote_source,
        "item_description": q.item_description, "notes": q.notes, "margin": margin,
    }


def evaluate(rows: list[dict]) -> None:
    """Score each quote 0-10 on the brief's eight criteria. Missing facts are not scored (never guessed);
    the overall score is the average of the criteria that are known, with equal weights."""
    known_prices = [r["landed_unit"] for r in rows]
    cheapest = min(known_prices) if known_prices else None
    for r in rows:
        c: dict[str, float | None] = {}
        c["price"] = round(10 * cheapest / r["landed_unit"], 1) if cheapest and r["landed_unit"] else None
        c["moq"] = _lin(r["moq_budget_pct"], 10, 60) if r["moq_budget_pct"] is not None else None
        for k in ("quality", "communication", "reliability"):
            v = r[f"{k}_rating"]
            c[k] = float(v * 2) if v else None
        c["delivery"] = _lin(r["lead_time_days"], 7, 45) if r["lead_time_days"] is not None else None
        c["invoice"] = None if r["gst_invoice"] is None else (10.0 if r["gst_invoice"] else 0.0)
        cp, pl = r["custom_packaging"], r["private_label"]
        c["packaging"] = None if cp is None and pl is None else round(7.0 * bool(cp) + 3.0 * bool(pl), 1)
        known = [v for v in c.values() if v is not None]
        r["criteria"] = c
        r["criteria_known"] = len(known)
        r["overall"] = round(10 * sum(known) / len(known)) if known else None
        warn = []
        if r["supplier_status"] != "verified":
            warn.append("Supplier not verified yet")
        if r["expired"]:
            warn.append("Quote has expired")
        if r["gst_invoice"] is False:
            warn.append("No GST invoice: you cannot claim input tax credit")
        if r["sourcing_pct"] is not None and r["sourcing_pct"] > 35:
            warn.append(f"Costs {r['sourcing_pct']}% of the selling price (target 20-35%)")
        if r["moq_budget_pct"] is not None and r["moq_budget_pct"] > 50:
            warn.append(f"First order at MOQ uses {r['moq_budget_pct']}% of your budget")
        if r["margin"] and not r["margin"]["meets_target"]:
            warn.append(f"Margin {r['margin']['margin_pct']}% is below your target")
        if len(known) < 5:
            warn.append(f"Only {len(known)} of 8 criteria known: add ratings, lead time or packaging details")
        r["warnings"] = warn


def recommendation(rows: list[dict]) -> str | None:
    usable = [r for r in rows if r["overall"] is not None and not r["expired"]]
    if not usable:
        return None
    best = max(usable, key=lambda r: (r["supplier_status"] == "verified", r["overall"], -r["landed_unit"]))
    top = max(usable, key=lambda r: r["overall"])
    msg = f"{best['supplier_name']} looks strongest overall ({best['overall']}/100 on {best['criteria_known']} of 8 criteria)"
    if best["supplier_status"] != "verified":
        msg += ", but is not verified yet: finish the verification checklist before ordering"
    elif top is not best:
        msg += f". {top['supplier_name']} scores higher ({top['overall']}) but is not verified"
    return msg + "."


# ---------------- Scoring input ----------------

def availability(db: Session) -> dict[int, dict]:
    """Per product: what supplier evidence exists. Simulated suppliers only count for simulated products."""
    products = {p.id: p for p in db.scalars(select(Product))}
    suppliers = list(db.scalars(select(Supplier).where(Supplier.status != "rejected")))
    out: dict[int, dict] = {}
    quotes = db.execute(select(SupplierQuote.product_id, Supplier.status, Supplier.is_simulated, Supplier.name)
                        .join(Supplier, Supplier.id == SupplierQuote.supplier_id)
                        .where(SupplierQuote.product_id.is_not(None), Supplier.status != "rejected")).all()
    for pid, status, sim, name in quotes:
        p = products.get(pid)
        if p is None or (sim and not p.is_simulated):
            continue
        d = out.setdefault(pid, _empty())
        if status == "verified":
            d["verified_quote"] = True
            d["verified_names"].append(name)
        else:
            d["lead_quote"] = True
    by_cat: dict[str, list[Supplier]] = {}
    for s in suppliers:
        for c in s.categories or []:
            by_cat.setdefault(c.strip().lower(), []).append(s)
    for p in products.values():
        for s in by_cat.get((p.category or "").strip().lower(), []):
            if s.is_simulated and not p.is_simulated:
                continue
            d = out.setdefault(p.id, _empty())
            if s.status == "verified":
                d["verified_in_category"] = True
            else:
                d["lead_in_category"] = True
    return out


def _empty() -> dict:
    return {"verified_quote": False, "lead_quote": False, "verified_in_category": False, "lead_in_category": False, "verified_names": []}


# ---------------- Directory search links (open in the user's browser; nothing is scraped) ----------------

def directory_links(query: str, city: str | None) -> list[dict]:
    q = query.strip()
    where = f" {city}" if city else ""
    g = lambda s: "https://www.google.com/search?q=" + quote_plus(s)  # noqa: E731
    return [
        {"name": "IndiaMART", "url": "https://dir.indiamart.com/search.mp?ss=" + quote_plus(f"{q}{where}"),
         "note": "India's largest B2B directory. Check the 'GST' and 'TrustSEAL' badges and years in business."},
        {"name": "IndiaMART via Google", "url": g(f"{q}{where} manufacturer site:indiamart.com"),
         "note": "Google search limited to IndiaMART listings, if the direct search link does not filter by city."},
        {"name": "TradeIndia", "url": g(f"{q}{where} manufacturer site:tradeindia.com"),
         "note": "Another large B2B directory with GST-verified seller badges."},
        {"name": "Udaan", "url": g(f"{q} site:udaan.com"),
         "note": "Wholesale app for small retailers; good for checking wholesale price levels."},
        {"name": "Manufacturer websites", "url": g(f"{q}{where} manufacturer OR wholesaler -site:amazon.in -site:flipkart.com"),
         "note": "Direct manufacturer sites, skipping marketplaces."},
    ]


# ---------------- Demo data ----------------

DEMO_SUPPLIERS = [
    ("Demo Supplier A (simulated)", "Mumbai", "Maharashtra", 0.26, 300, 12, True, None, 4, 3),
    ("Demo Supplier B (simulated)", "Ahmedabad", "Gujarat", 0.22, 1000, 25, True, True, 3, 4),
    ("Demo Supplier C (simulated)", "Delhi", "Delhi", 0.31, 100, 7, None, False, None, 5),
]


def seed_demo_suppliers(db: Session) -> int:
    """Three clearly simulated suppliers with quotes for the two best demo products, so the comparison screen has
    something to show. No contact details, never verified, and they only count towards simulated products."""
    if db.scalar(select(Supplier.id).limit(1)):
        return 0
    if db.scalar(select(AuditLog.id).where(AuditLog.action.like("supplier.%")).limit(1)):
        return 0  # the user has worked with suppliers (e.g. deleted the demo ones): don't bring demo suppliers back
    top = list(db.scalars(select(Product).where(Product.is_simulated.is_(True), Product.current_price.is_not(None))
                          .order_by(Product.opportunity_score.desc().nulls_last(), Product.id).limit(2)))
    if not top:
        return 0
    cats = sorted({p.category for p in top if p.category})
    for name, city, state, share, moq, lead, invoice, pack, quality, comms in DEMO_SUPPLIERS:
        s = Supplier(name=name, company_name=None, city=city, state=state, categories=cats, source="demo",
                     is_simulated=True, gst_invoice=invoice, custom_packaging=pack, quality_rating=quality,
                     communication_rating=comms, created_by="system-seed",
                     notes="Simulated supplier for exploring the app. Not a real business; no contact details.")
        db.add(s)
        db.flush()
        for p in top:
            db.add(SupplierQuote(supplier_id=s.id, product_id=p.id, unit_price=round(float(p.current_price) * share, 0),
                                 gst_pct=18, moq=moq, lead_time_days=lead, freight_per_unit=4, gst_invoice=invoice,
                                 is_simulated=True, quote_source="Simulated demo quote", created_by="system-seed"))
    db.commit()
    return len(DEMO_SUPPLIERS)
