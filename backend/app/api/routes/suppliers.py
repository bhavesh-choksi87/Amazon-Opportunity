"""Supplier research (Phase 6): supplier database, quotes, comparison, verification, search and import."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.auth import CurrentUser, get_current_user
from app.core.db import get_db
from app.integrations import supplier_search
from app.integrations.base import ProviderError
from app.integrations.supplier_import import parse as parse_supplier_file
from app.models import (
    ApiUsage,
    AuditLog,
    Product,
    ProfitCalculation,
    Supplier,
    SupplierQuote,
)
from app.services.profit import calculate
from app.services.profit_store import (
    defaults_for_product,
    latest_profile,
    load_schedule,
)
from app.services.scoring import recalculate_all
from app.services.suppliers import (
    CRITERIA,
    HUBS,
    VERIFICATION_STEPS,
    apply_status,
    check_gstin,
    derive_status,
    directory_links,
    evaluate,
    missing_required,
    quote_row,
    recommendation,
    set_step,
    verification_view,
)

router = APIRouter(prefix="/api", tags=["suppliers"])
MAX_UPLOAD_BYTES = 4 * 1024 * 1024  # Vercel's request body limit is about 4.5 MB


def _clean_url(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    if not v:
        return None
    if not v.startswith(("http://", "https://")):
        v = "https://" + v
    return v


class SupplierIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    company_name: str | None = Field(None, max_length=200)
    website: str | None = Field(None, max_length=500)
    city: str | None = Field(None, max_length=80)
    state: str | None = Field(None, max_length=80)
    address: str | None = Field(None, max_length=1000)
    categories: list[str] = Field(default_factory=list, max_length=20)
    contact_person: str | None = Field(None, max_length=200)
    phone: str | None = Field(None, max_length=40)
    email: str | None = Field(None, max_length=200)
    contact_source: str | None = Field(None, max_length=300)
    catalogue_url: str | None = Field(None, max_length=500)
    gstin: str | None = Field(None, max_length=20)
    gst_invoice: bool | None = None
    custom_packaging: bool | None = None
    private_label: bool | None = None
    quality_rating: int | None = Field(None, ge=1, le=5)
    communication_rating: int | None = Field(None, ge=1, le=5)
    reliability_rating: int | None = Field(None, ge=1, le=5)
    notes: str | None = Field(None, max_length=5000)
    source: Literal["manual", "web_search"] = "manual"
    source_url: str | None = Field(None, max_length=1000)

    @field_validator("website", "catalogue_url", "source_url")
    @classmethod
    def _url(cls, v):
        return _clean_url(v)

    @field_validator("gstin")
    @classmethod
    def _gstin(cls, v):
        return (v.strip().upper() or None) if v else None

    @field_validator("categories")
    @classmethod
    def _cats(cls, v):
        return [c.strip()[:120] for c in v if c and c.strip()]


class SupplierPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    company_name: str | None = Field(None, max_length=200)
    website: str | None = Field(None, max_length=500)
    city: str | None = Field(None, max_length=80)
    state: str | None = Field(None, max_length=80)
    address: str | None = Field(None, max_length=1000)
    categories: list[str] | None = Field(None, max_length=20)
    contact_person: str | None = Field(None, max_length=200)
    phone: str | None = Field(None, max_length=40)
    email: str | None = Field(None, max_length=200)
    contact_source: str | None = Field(None, max_length=300)
    catalogue_url: str | None = Field(None, max_length=500)
    gstin: str | None = Field(None, max_length=20)
    gst_invoice: bool | None = None
    custom_packaging: bool | None = None
    private_label: bool | None = None
    quality_rating: int | None = Field(None, ge=1, le=5)
    communication_rating: int | None = Field(None, ge=1, le=5)
    reliability_rating: int | None = Field(None, ge=1, le=5)
    notes: str | None = Field(None, max_length=5000)
    last_contacted_at: datetime | None = None
    # "verified" is not settable: it comes only from the checklist
    status: Literal["lead", "contacted", "rejected"] | None = None

    @field_validator("website", "catalogue_url")
    @classmethod
    def _url(cls, v):
        return _clean_url(v)

    @field_validator("gstin")
    @classmethod
    def _gstin(cls, v):
        return (v.strip().upper() or None) if v else None


class StepIn(BaseModel):
    step: str
    done: bool
    note: str | None = Field(None, max_length=1000)


class QuoteIn(BaseModel):
    product_id: int | None = None
    item_description: str | None = Field(None, max_length=1000)
    unit_price: float = Field(..., gt=0, le=1_000_000)
    gst_pct: float | None = Field(None, ge=0, le=40)
    moq: int | None = Field(None, ge=1, le=10_000_000)
    sample_price: float | None = Field(None, ge=0)
    freight_per_unit: float | None = Field(None, ge=0)
    lead_time_days: int | None = Field(None, ge=0, le=365)
    gst_invoice: bool | None = None
    custom_packaging: bool | None = None
    packaging_notes: str | None = Field(None, max_length=1000)
    quoted_at: datetime | None = None
    valid_until: datetime | None = None
    quote_source: str | None = Field(None, max_length=300)
    notes: str | None = Field(None, max_length=2000)


class UseQuoteIn(BaseModel):
    name: str | None = Field(None, max_length=200)


def _dec(v):
    return None if v is None else Decimal(str(v))


def _quote_out(q: SupplierQuote, product: Product | None = None) -> dict:
    return {"id": q.id, "supplier_id": q.supplier_id, "product_id": q.product_id,
            "product_title": product.title if product else None, "product_asin": product.asin if product else None,
            "item_description": q.item_description, "unit_price": q.unit_price, "gst_pct": q.gst_pct, "moq": q.moq,
            "sample_price": q.sample_price, "freight_per_unit": q.freight_per_unit, "lead_time_days": q.lead_time_days,
            "gst_invoice": q.gst_invoice, "custom_packaging": q.custom_packaging, "packaging_notes": q.packaging_notes,
            "quoted_at": q.quoted_at, "valid_until": q.valid_until, "quote_source": q.quote_source, "notes": q.notes,
            "is_simulated": q.is_simulated, "created_at": q.created_at}


def _supplier_out(s: Supplier, quote_count: int | None = None) -> dict:
    return {
        "id": s.id, "name": s.name, "company_name": s.company_name, "website": s.website, "city": s.city,
        "state": s.state, "address": s.address, "categories": s.categories or [], "contact_person": s.contact_person,
        "phone": s.phone, "email": s.email, "contact_source": s.contact_source, "catalogue_url": s.catalogue_url,
        "gstin": s.gstin, "gstin_check": check_gstin(s.gstin), "gst_invoice": s.gst_invoice,
        "custom_packaging": s.custom_packaging, "private_label": s.private_label, "quality_rating": s.quality_rating,
        "communication_rating": s.communication_rating, "reliability_rating": s.reliability_rating,
        "status": s.status, "verified_at": s.verified_at, "last_contacted_at": s.last_contacted_at, "notes": s.notes,
        "source": s.source, "source_url": s.source_url, "is_simulated": s.is_simulated, "created_at": s.created_at,
        "updated_at": s.updated_at, "quote_count": quote_count if quote_count is not None else len(s.quotes),
        "verification_missing": missing_required(s),
    }


def _get_supplier(db: Session, supplier_id: int) -> Supplier:
    s = db.get(Supplier, supplier_id)
    if s is None:
        raise HTTPException(404, "Supplier not found")
    return s


@router.get("/suppliers/meta")
def meta(_user: CurrentUser = Depends(get_current_user)):
    return {
        "hubs": HUBS,
        "steps": [{"key": s.key, "label": s.label, "how": s.how, "required": s.required} for s in VERIFICATION_STEPS],
        "criteria": [{"key": k, "label": label} for k, label in CRITERIA],
        "web_search": {"configured": supplier_search.is_configured(), "provider": "Brave Search API",
                       "setup": "Create a key at api-dashboard.search.brave.com (Search plan; Brave adds a $5 credit "
                                "each month, about 1,000 searches) and set BRAVE_SEARCH_API_KEY on the backend."},
        "gst_portal_url": "https://services.gst.gov.in/services/searchtp",
    }


@router.get("/suppliers")
def list_suppliers(status: str | None = None, city: str | None = None, category: str | None = None,
                   q: str | None = Query(None, max_length=200), db: Session = Depends(get_db),
                   _user: CurrentUser = Depends(get_current_user)):
    stmt = select(Supplier).order_by(Supplier.status == "rejected", Supplier.updated_at.desc())
    if status:
        stmt = stmt.where(Supplier.status == status)
    if city:
        stmt = stmt.where(func.lower(Supplier.city) == city.strip().lower())
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(Supplier.name).like(like), func.lower(Supplier.company_name).like(like),
                              func.lower(Supplier.notes).like(like)))
    rows = list(db.scalars(stmt.limit(500)))
    if category:
        c = category.strip().lower()
        rows = [s for s in rows if any(c == x.lower() for x in s.categories or [])]
    counts = dict(db.execute(select(SupplierQuote.supplier_id, func.count()).group_by(SupplierQuote.supplier_id)).all())
    totals = dict(db.execute(select(Supplier.status, func.count()).group_by(Supplier.status)).all())
    return {"items": [_supplier_out(s, counts.get(s.id, 0)) for s in rows], "counts": totals}


@router.post("/suppliers", status_code=201)
def create_supplier(body: SupplierIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    if body.source_url:
        dup = db.scalar(select(Supplier).where(Supplier.source_url == body.source_url))
        if dup:
            raise HTTPException(409, f"Already saved as '{dup.name}' (supplier {dup.id}).")
    s = Supplier(**body.model_dump(), created_by=user.id, status="lead", verification={})
    db.add(s)
    db.flush()
    db.add(AuditLog(user_id=user.id, action="supplier.create", detail={"id": s.id, "source": s.source}))
    db.commit()
    recalculate_all(db)
    db.refresh(s)
    return _supplier_out(s)


@router.get("/suppliers/search")
def search_suppliers(q: str = Query(..., min_length=2, max_length=200), city: str | None = Query(None, max_length=80),
                     directory: Literal["any", "indiamart", "tradeindia", "udaan"] = "any",
                     db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    out = {"query": q, "city": city, "links": directory_links(q, city), "configured": supplier_search.is_configured(),
           "results": [], "error": None,
           "note": "Web results are pages, not suppliers. Open them, check the business, and save the ones worth contacting as leads."}
    if not out["configured"]:
        return out
    status = None
    try:
        results, status = supplier_search.search(q, city, None if directory == "any" else directory)
    except ProviderError as e:
        out["error"] = str(e)
        results = []
    db.add(ApiUsage(provider="brave_search", endpoint="web/search", tokens_consumed=1 if status else 0,
                    status_code=status or 0))
    db.commit()
    saved = {u: i for u, i in db.execute(select(Supplier.source_url, Supplier.id)
                                         .where(Supplier.source_url.in_([r.url for r in results]))).all()} if results else {}
    out["results"] = [{"title": r.title, "url": r.url, "description": r.description, "site": r.site,
                       "saved_supplier_id": saved.get(r.url)} for r in results]
    return out


@router.post("/suppliers/import")
async def import_suppliers(file: UploadFile = File(...), db: Session = Depends(get_db),
                           user: CurrentUser = Depends(get_current_user)):
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File is larger than 4 MB.")
    try:
        parsed = parse_supplier_file(file.filename or "upload.csv", content)
    except ProviderError as e:
        raise HTTPException(422, str(e)) from e
    existing = {(s.name.lower(), (s.city or "").lower()): s for s in db.scalars(select(Supplier))}
    by_asin = {a: i for a, i in db.execute(select(Product.asin, Product.id)).all()}
    created = updated = quotes = 0
    warnings = list(parsed.warnings)
    for row in parsed.rows:
        key = (row.supplier["name"].lower(), (row.supplier["city"] or "").lower())
        s = existing.get(key)
        if s is None:
            s = Supplier(**row.supplier, source="csv_import", status="lead", verification={}, created_by=user.id,
                         contact_source=f"Your file {file.filename}" if (row.supplier["phone"] or row.supplier["email"]) else None)
            db.add(s)
            db.flush()
            existing[key] = s
            created += 1
        else:
            for k, v in row.supplier.items():  # fill gaps only; never overwrite what the user already entered
                if v not in (None, [], "") and getattr(s, k) in (None, [], ""):
                    setattr(s, k, v)
            updated += 1
        if row.quote:
            pid = by_asin.get(row.asin) if row.asin else None
            if row.asin and pid is None:
                warnings.append(f"Row {row.line}: ASIN {row.asin} is not in your products; quote saved without a product link.")
            db.add(SupplierQuote(supplier_id=s.id, product_id=pid, created_by=user.id,
                                 quote_source=f"Imported from {file.filename}", **row.quote))
            quotes += 1
    db.add(AuditLog(user_id=user.id, action="supplier.import",
                    detail={"file": file.filename, "created": created, "updated": updated, "quotes": quotes}))
    db.commit()
    recalculate_all(db)
    return {"created": created, "updated": updated, "quotes": quotes, "warnings": warnings[:50]}


@router.get("/suppliers/{supplier_id}")
def get_supplier(supplier_id: int, db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    s = _get_supplier(db, supplier_id)
    pids = {q.product_id for q in s.quotes if q.product_id}
    products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(pids)))} if pids else {}
    return {**_supplier_out(s), "verification": verification_view(s),
            "quotes": [_quote_out(q, products.get(q.product_id)) for q in s.quotes]}


@router.patch("/suppliers/{supplier_id}")
def patch_supplier(supplier_id: int, body: SupplierPatch, db: Session = Depends(get_db),
                   user: CurrentUser = Depends(get_current_user)):
    s = _get_supplier(db, supplier_id)
    data = body.model_dump(exclude_unset=True)
    status = data.pop("status", None)
    if "categories" in data and data["categories"] is not None:
        data["categories"] = [c.strip()[:120] for c in data["categories"] if c and c.strip()]
    for k, v in data.items():
        if k == "name" and not v:
            continue
        setattr(s, k, v)
    if "gstin" in data:  # a changed GSTIN must be checked again
        v = dict(s.verification or {})
        if v.get("gstin_checked", {}).get("done"):
            v["gstin_checked"] = {**v["gstin_checked"], "done": False, "note": "GSTIN changed: check it again"}
            s.verification = v
    before = (s.status, list(s.categories or []))
    if status == "rejected":
        s.status, s.verified_at = "rejected", None
    else:
        if status:
            s.status = status
            if status == "contacted" and not s.last_contacted_at:
                s.last_contacted_at = datetime.now(timezone.utc)
        if s.status != "rejected" and (not status or derive_status(s) == "verified"):
            apply_status(s)  # the checklist decides "verified"; an explicit lead/contacted choice is otherwise kept
    db.add(AuditLog(user_id=user.id, action="supplier.update", detail={"id": s.id, "fields": sorted(body.model_fields_set)}))
    db.commit()
    if before != (s.status, list(s.categories or [])):
        recalculate_all(db)  # supplier evidence feeds the opportunity score
    db.refresh(s)
    return get_supplier(s.id, db, user)


@router.post("/suppliers/{supplier_id}/verification")
def verify_step(supplier_id: int, body: StepIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    s = _get_supplier(db, supplier_id)
    if s.is_simulated and body.done:
        raise HTTPException(422, "Simulated demo suppliers cannot be verified.")
    before = s.status
    try:
        set_step(s, body.step, body.done, body.note, user.id)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    db.add(AuditLog(user_id=user.id, action="supplier.verify_step",
                    detail={"id": s.id, "step": body.step, "done": body.done, "status": s.status}))
    db.commit()
    if before != s.status:
        recalculate_all(db)
    return get_supplier(s.id, db, user)


@router.delete("/suppliers/{supplier_id}")
def delete_supplier(supplier_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    s = _get_supplier(db, supplier_id)
    db.delete(s)
    db.add(AuditLog(user_id=user.id, action="supplier.delete", detail={"id": supplier_id, "name": s.name}))
    db.commit()
    recalculate_all(db)
    return {"deleted": supplier_id}


@router.post("/suppliers/{supplier_id}/quotes", status_code=201)
def add_quote(supplier_id: int, body: QuoteIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    s = _get_supplier(db, supplier_id)
    if body.product_id is not None and db.get(Product, body.product_id) is None:
        raise HTTPException(404, "Product not found")
    if body.product_id is None and not body.item_description:
        raise HTTPException(422, "Link the quote to a product or describe the item quoted.")
    d = body.model_dump()
    for k in ("unit_price", "gst_pct", "sample_price", "freight_per_unit"):
        d[k] = _dec(d[k])
    if d["quoted_at"] is None:
        d.pop("quoted_at")
    q = SupplierQuote(supplier_id=s.id, created_by=user.id, is_simulated=False, **d)
    db.add(q)
    db.add(AuditLog(user_id=user.id, action="quote.create", detail={"supplier_id": s.id, "product_id": body.product_id}))
    db.commit()
    recalculate_all(db)
    return _quote_out(q, db.get(Product, q.product_id) if q.product_id else None)


@router.delete("/supplier-quotes/{quote_id}")
def delete_quote(quote_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    q = db.get(SupplierQuote, quote_id)
    if q is None:
        raise HTTPException(404, "Quote not found")
    db.delete(q)
    db.add(AuditLog(user_id=user.id, action="quote.delete", detail={"id": quote_id}))
    db.commit()
    recalculate_all(db)
    return {"deleted": quote_id}


def _profit_inputs_for_quote(db: Session, p: Product, q: SupplierQuote) -> dict:
    """The product's latest saved calculator inputs (or defaults), with the purchase side taken from the quote."""
    from app.api.routes.profit import ProfitIn

    saved = db.scalar(select(ProfitCalculation).where(ProfitCalculation.product_id == p.id)
                      .order_by(ProfitCalculation.created_at.desc(), ProfitCalculation.id.desc()).limit(1))
    base = dict(saved.inputs) if saved else ProfitIn(**defaults_for_product(p, latest_profile(db))).model_dump()
    base["purchase_cost"] = float(q.unit_price)
    if q.gst_pct is not None:
        base["purchase_gst_pct"] = float(q.gst_pct)
    if q.freight_per_unit is not None:
        base["inbound_transport"] = float(q.freight_per_unit)
    if q.moq:
        base["order_quantity"] = max(int(base.get("order_quantity") or 0), q.moq)
    if (q.gst_invoice if q.gst_invoice is not None else q.supplier.gst_invoice) is False:
        base["itc_claimable"] = False
    return ProfitIn(**base).model_dump()


@router.get("/products/{product_id}/supplier-quotes")
def compare_quotes(product_id: int, db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    from app.api.routes.profit import ProfitIn

    p = db.get(Product, product_id)
    if p is None:
        raise HTTPException(404, "Product not found")
    quotes = list(db.scalars(select(SupplierQuote).options(selectinload(SupplierQuote.supplier))
                             .where(SupplierQuote.product_id == p.id).order_by(SupplierQuote.quoted_at.desc())))
    profile = latest_profile(db)
    budget = float(profile.budget_inr) if profile else 75000.0
    schedule = load_schedule(db)
    price = float(p.current_price) if p.current_price is not None else None
    now = datetime.now(timezone.utc)
    rows = []
    for q in quotes:
        margin = None
        if price:
            r = calculate(ProfitIn(**_profit_inputs_for_quote(db, p, q)).to_inputs(), schedule, with_break_even=False)
            margin = {"margin_pct": r.margin_pct, "contribution": r.contribution, "meets_target": r.meets_target,
                      "working_capital": r.working_capital, "channel_label": r.channel_label}
        rows.append(quote_row(q, price, budget, margin, now))
    evaluate(rows)
    rows.sort(key=lambda r: (r["expired"], -(r["overall"] or -1)))
    return {"product_id": p.id, "selling_price": price, "budget": budget, "quotes": rows,
            "recommendation": recommendation(rows), "criteria": [{"key": k, "label": label} for k, label in CRITERIA],
            "method": "Each quote gets 0-10 on the eight criteria from the brief, with equal weight. Price compares landed "
                      "cost (price + freight) with the cheapest quote; MOQ compares the first order's cash with your "
                      "budget (10% or less = 10, 60% or more = 0); delivery is 10 at 7 days or less and 0 at 45; quality, "
                      "communication and reliability are your own 1-5 ratings; GST invoice is yes 10 / no 0; packaging "
                      "is custom packaging 7 + private label 3. Unknown criteria are left out, not guessed. Verification "
                      "is shown separately and is not part of the number.",
            "is_simulated": p.is_simulated}


@router.post("/supplier-quotes/{quote_id}/use-in-profit")
def use_quote_in_profit(quote_id: int, body: UseQuoteIn, db: Session = Depends(get_db),
                        user: CurrentUser = Depends(get_current_user)):
    """Save a profit calculation for the quote's product using the quoted costs. The opportunity score then uses it."""
    from app.api.routes.profit import SaveIn, save_product_profit

    q = db.get(SupplierQuote, quote_id)
    if q is None:
        raise HTTPException(404, "Quote not found")
    if q.product_id is None:
        raise HTTPException(422, "This quote is not linked to a product.")
    p = db.get(Product, q.product_id)
    inputs = _profit_inputs_for_quote(db, p, q)
    name = body.name or f"Quote: {q.supplier.name} ₹{float(q.unit_price):,.0f}" + (f" × MOQ {q.moq}" if q.moq else "")
    return save_product_profit(p.id, SaveIn(**inputs, name=name[:200]), db, user)
