import csv
import io
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, get_current_user
from app.core.db import get_db
from app.models import AuditLog, Product
from app.schemas.api import ProductDetailOut, ProductOut, ProductPage, ProductUpdateIn, SnapshotOut
from app.services.categories import descendant_ids
from app.services.screening import FLAG_LABELS

router = APIRouter(prefix="/api/products", tags=["products"])

SortKey = Literal["rank", "-rank", "price", "-price", "reviews", "-reviews", "updated", "-updated", "title", "-score", "score"]
SORTS = {
    "-score": Product.opportunity_score.desc().nulls_last(),
    "score": Product.opportunity_score.asc().nulls_last(),
    "rank": Product.sales_rank.asc().nulls_last(),
    "-rank": Product.sales_rank.desc().nulls_last(),
    "price": Product.current_price.asc().nulls_last(),
    "-price": Product.current_price.desc().nulls_last(),
    "reviews": Product.review_count.asc().nulls_last(),
    "-reviews": Product.review_count.desc().nulls_last(),
    "updated": Product.last_updated_at.asc(),
    "-updated": Product.last_updated_at.desc(),
    "title": Product.title.asc(),
}


def to_out(p: Product) -> ProductOut:
    out = ProductOut.model_validate(p)
    if p.sales_rank is not None and p.previous_sales_rank is not None:
        out.rank_change = p.previous_sales_rank - p.sales_rank  # lower rank is better
    return out


@dataclass
class ProductFilters:
    q: str | None = None
    category: str | None = None
    subcategory: str | None = None
    category_id: str | None = None
    passes_only: bool = False
    include_simulated: bool = True
    min_price: Decimal | None = None
    max_price: Decimal | None = None
    max_weight: int | None = None
    max_offers: int | None = None
    min_reviews: int | None = None
    max_reviews: int | None = None
    min_rating: Decimal | None = None
    max_side_cm: Decimal | None = None
    min_demand: int | None = None
    confidence: Literal["low", "medium", "high"] | None = None
    status: Literal["new", "investigating", "sample_requested", "watchlist", "rejected", "shortlisted"] | None = None
    include_rejected: bool = False
    source: str | None = None
    flag: str | None = None
    min_score: int | None = None
    min_confidence: int | None = None
    competition: Literal["LOW", "MODERATE", "HIGH", "VERY HIGH"] | None = None


def filtered_query(f: ProductFilters, db: Session | None = None) -> Select:
    q, category, passes_only, include_simulated = f.q, f.category, f.passes_only, f.include_simulated
    min_price, max_price, max_weight, max_offers, source = f.min_price, f.max_price, f.max_weight, f.max_offers, f.source
    stmt = select(Product)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Product.title.ilike(like), Product.asin.ilike(like), Product.brand.ilike(like)))
    if category:
        stmt = stmt.where(Product.category == category)
    if passes_only:
        stmt = stmt.where(Product.passes_filters.is_(True))
    if not include_simulated:
        stmt = stmt.where(Product.is_simulated.is_(False))
    if min_price is not None:
        stmt = stmt.where(Product.current_price >= min_price)
    if max_price is not None:
        stmt = stmt.where(Product.current_price <= max_price)
    if max_weight is not None:
        stmt = stmt.where(Product.weight_grams <= max_weight)
    if max_offers is not None:
        stmt = stmt.where(Product.offer_count <= max_offers)
    if source:
        stmt = stmt.where(Product.data_source == source)
    if f.subcategory:
        stmt = stmt.where(Product.subcategory == f.subcategory)
    if f.category_id:
        # exact category, or (for demo IDs, which are path-like) anything under it
        ids = descendant_ids(db, f.category_id) if db is not None else {f.category_id}
        stmt = stmt.where(or_(Product.category_external_id.in_(ids),
                              Product.category_external_id.startswith(f.category_id + "/")))
    if f.min_reviews is not None:
        stmt = stmt.where(Product.review_count >= f.min_reviews)
    if f.max_reviews is not None:
        stmt = stmt.where(Product.review_count <= f.max_reviews)
    if f.min_rating is not None:
        stmt = stmt.where(Product.rating >= f.min_rating)
    if f.max_side_cm is not None:
        stmt = stmt.where(func.greatest(Product.length_cm, Product.width_cm, Product.height_cm) <= f.max_side_cm)
    if f.min_demand is not None:
        stmt = stmt.where(Product.estimated_monthly_demand >= f.min_demand)
    if f.confidence:
        stmt = stmt.where(Product.data_confidence == f.confidence)
    if f.min_score is not None:
        stmt = stmt.where(Product.opportunity_score >= f.min_score)
    if f.min_confidence is not None:
        stmt = stmt.where(Product.score_confidence >= f.min_confidence)
    if f.competition:
        stmt = stmt.where(Product.competition_level == f.competition)
    if f.status == "shortlisted":
        stmt = stmt.where(Product.status.in_(["investigating", "sample_requested", "watchlist"]))
    elif f.status:
        stmt = stmt.where(Product.status == f.status)
    elif not f.include_rejected:
        stmt = stmt.where(Product.status != "rejected")
    return stmt


@router.get("", response_model=ProductPage)
def list_products(
    f: Annotated[ProductFilters, Depends()],
    sort: SortKey = "rank",
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    db: Session = Depends(get_db),
    _user: CurrentUser = Depends(get_current_user),
):
    rows = list(db.scalars(filtered_query(f, db).order_by(SORTS[sort], Product.id)))
    if f.flag:  # JSON list membership, done in Python for portability
        rows = [p for p in rows if f.flag in (p.risk_flags or [])]
    total = len(rows)
    start = (page - 1) * page_size
    return ProductPage(items=[to_out(p) for p in rows[start : start + page_size]], total=total, page=page, page_size=page_size)


@router.get("/subcategories", response_model=list[str])
def subcategories(category: str | None = None, db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    stmt = select(Product.subcategory).distinct().order_by(Product.subcategory)
    if category:
        stmt = stmt.where(Product.category == category)
    return [c for c in db.scalars(stmt) if c]


@router.get("/compare", response_model=list[ProductDetailOut])
def compare(ids: str = Query(..., description="Comma-separated product IDs, up to 4"),
            db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    try:
        id_list = [int(x) for x in ids.split(",") if x.strip()][:4]
    except ValueError as exc:
        raise HTTPException(422, "ids must be numbers") from exc
    products = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(id_list)))}
    return [detail(products[i]) for i in id_list if i in products]


@router.get("/categories", response_model=list[str])
def categories(db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    return [c for c in db.scalars(select(Product.category).distinct().order_by(Product.category)) if c]


@router.get("/export.csv")
def export_csv(
    f: Annotated[ProductFilters, Depends()],
    db: Session = Depends(get_db),
    _user: CurrentUser = Depends(get_current_user),
):
    stmt = filtered_query(f, db)
    rows = [p for p in db.scalars(stmt.order_by(SORTS["rank"], Product.id)) if not f.flag or f.flag in (p.risk_flags or [])]
    buf = io.StringIO()
    w = csv.writer(buf)
    cols = ["asin", "title", "category", "subcategory", "current_price", "previous_price", "sales_rank",
            "previous_sales_rank", "review_count", "rating", "offer_count", "estimated_monthly_demand",
            "demand_source", "weight_grams", "data_source", "data_confidence", "is_simulated", "risk_flags",
            "passes_filters", "opportunity_score", "score_confidence", "score_class", "competition_level",
            "status", "notes", "url", "last_updated_at"]
    w.writerow(cols)
    for p in rows:
        w.writerow([";".join(p.risk_flags or []) if c == "risk_flags" else getattr(p, c) for c in cols])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=products.csv"},
    )


def detail(p: Product) -> ProductDetailOut:
    base = to_out(p)
    return ProductDetailOut(
        **base.model_dump(),
        history=[SnapshotOut.model_validate(s) for s in p.snapshots],
        flag_labels={f: FLAG_LABELS.get(f, f) for f in p.risk_flags or []},
    )


@router.get("/{product_id}", response_model=ProductDetailOut)
def get_product(product_id: int, db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    p = db.get(Product, product_id)
    if p is None:
        raise HTTPException(404, "Product not found")
    return detail(p)


@router.patch("/{product_id}", response_model=ProductOut)
def update_product(product_id: int, body: ProductUpdateIn, db: Session = Depends(get_db),
                   user: CurrentUser = Depends(get_current_user)):
    """Record the user's decision (investigate, request sample, watchlist, reject) and notes.
    This only labels the product in this app; it never buys stock or touches Amazon."""
    p = db.get(Product, product_id)
    if p is None:
        raise HTTPException(404, "Product not found")
    changes = body.model_dump(exclude_unset=True)
    if "status" in changes and changes["status"] is not None and changes["status"] != p.status:
        db.add(AuditLog(user_id=user.id, action="product.status", detail={"product_id": p.id, "from": p.status, "to": changes["status"]}))
        p.status = changes["status"]
        p.status_updated_at = datetime.now(timezone.utc)
    if "notes" in changes:
        p.notes = changes["notes"]
    rescore = False
    if "trend_keyword" in changes:
        p.trend_keyword = (changes["trend_keyword"] or "").strip().lower() or None
        rescore = True
    db.commit()
    if rescore:
        from app.services.scoring import recalculate_all

        recalculate_all(db)
    return to_out(p)
