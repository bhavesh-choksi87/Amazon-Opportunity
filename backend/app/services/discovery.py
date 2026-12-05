"""Product discovery: run a provider, upsert products (no duplicates), store history, screen."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.integrations.base import (
    DiscoveryRequest,
    DiscoveryResult,
    HistoryPoint,
    ProductRecord,
    ProviderError,
    UsageRecord,
)
from app.integrations.registry import get_provider
from app.models import (
    ApiUsage,
    AuditLog,
    DiscoveryRun,
    Product,
    ProductCategory,
    ProductSnapshot,
)
from app.services.screening import ScreeningFilters, compute_flags, passes

log = logging.getLogger(__name__)

UPDATABLE_FIELDS = [
    "title", "url", "category", "subcategory", "image_url", "brand", "current_price", "previous_price",
    "sales_rank", "previous_sales_rank", "review_count", "rating", "offer_count",
    "estimated_monthly_demand", "demand_source", "weight_grams", "length_cm", "width_cm", "height_cm",
    "data_confidence", "is_simulated", "category_external_id", "listed_since",
]
# Refreshing a product must not replace the category it was discovered under
REFRESH_SKIP_FIELDS = {"category", "category_external_id"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def screen_product(db: Session, product: Product, filters: ScreeningFilters | None = None) -> None:
    filters = filters or ScreeningFilters()
    history_points = 0
    if product.id is not None:
        history_points = db.scalar(
            select(func.count()).select_from(ProductSnapshot).where(ProductSnapshot.product_id == product.id)
        ) or 0
    product.risk_flags = compute_flags(
        title=product.title,
        category=product.category,
        price=product.current_price,
        weight_grams=product.weight_grams,
        dims_cm=(product.length_cm, product.width_cm, product.height_cm),
        offer_count=product.offer_count,
        review_count=product.review_count,
        rating=product.rating,
        history_points=history_points,
        filters=filters,
    )
    product.passes_filters = passes(product.risk_flags, filters)


def upsert_record(db: Session, record: ProductRecord, source: str, refresh: bool = False) -> tuple[Product, bool]:
    """Insert or update one product. Returns (product, created)."""
    product = db.scalar(select(Product).where(Product.marketplace == record.marketplace, Product.asin == record.asin))
    created = product is None
    now = _now()
    if created:
        product = Product(marketplace=record.marketplace, asin=record.asin, data_source=source, first_discovered_at=now)
        db.add(product)
    elif product.is_simulated and not record.is_simulated:
        product.data_source = source  # real data replaces simulated data

    old_price, old_rank = (None, None) if created else (product.current_price, product.sales_rank)
    for f in UPDATABLE_FIELDS:
        if refresh and not created and f in REFRESH_SKIP_FIELDS:
            continue
        value = getattr(record, f)
        # Never overwrite an observed value with "unknown"
        if value is not None or created:
            setattr(product, f, value)
    # Sources without history (SP-API, files) send one reading: the value it replaces becomes "previous".
    if not created and not record.history:
        if record.previous_price is None and record.current_price is not None and old_price is not None \
                and old_price != record.current_price:
            product.previous_price = old_price
        if record.previous_sales_rank is None and record.sales_rank is not None and old_rank is not None \
                and old_rank != record.sales_rank:
            product.previous_sales_rank = old_rank
    product.last_updated_at = now
    db.flush()

    history = record.history or [
        HistoryPoint(
            observed_at=now.replace(microsecond=0),
            price=record.current_price,
            sales_rank=record.sales_rank,
            review_count=record.review_count,
            rating=record.rating,
            offer_count=record.offer_count,
        )
    ]
    existing = set(
        db.scalars(
            select(ProductSnapshot.observed_at).where(
                ProductSnapshot.product_id == product.id, ProductSnapshot.source == source
            )
        )
    )
    for point in history:
        if point.observed_at in existing:
            continue
        existing.add(point.observed_at)
        db.add(
            ProductSnapshot(
                product_id=product.id,
                observed_at=point.observed_at,
                price=point.price,
                sales_rank=point.sales_rank,
                review_count=point.review_count,
                rating=point.rating,
                offer_count=point.offer_count,
                source=source,
                is_simulated=record.is_simulated,
            )
        )
    db.flush()
    screen_product(db, product)
    return product, created


def record_usage(db: Session, provider: str, usage: list[UsageRecord], run_id: int | None) -> None:
    for u in usage:
        db.add(ApiUsage(provider=provider, endpoint=u.endpoint, tokens_consumed=u.tokens_consumed,
                        tokens_left=u.tokens_left, status_code=u.status_code, run_id=run_id))


def ingest_records(
    db: Session, records: list[ProductRecord], source: str, params: dict | None = None,
    user_id: str | None = None, tokens_left: int | None = None, notes: list[str] | None = None,
    usage: list[UsageRecord] | None = None, refresh: bool = False,
) -> DiscoveryRun:
    run = DiscoveryRun(source=source, params=params or {}, triggered_by=user_id, started_at=_now())
    db.add(run)
    db.flush()
    seen_asins: set[str] = set()
    for record in records:
        if record.asin in seen_asins:
            continue  # duplicate inside the same batch
        seen_asins.add(record.asin)
        _, created = upsert_record(db, record, source, refresh=refresh)
        run.products_seen += 1
        if created:
            run.products_new += 1
        else:
            run.products_updated += 1
    run.tokens_left = tokens_left
    run.status = "succeeded"
    run.finished_at = _now()
    if notes:
        run.params = {**run.params, "notes": notes}
    record_usage(db, source, usage or [], run.id)
    db.add(AuditLog(user_id=user_id, action="discovery.ingest", detail={"source": source, "run_id": run.id, "seen": run.products_seen}))
    db.commit()
    if run.products_seen:
        from app.services.scoring import recalculate_all

        recalculate_all(db)  # new data changes competitors and scores
    return run


def _failed_run(db: Session, source: str, params: dict, exc: Exception, provider, user_id: str | None) -> DiscoveryRun:
    log.warning("Run via %s failed: %s", source, exc)
    run = DiscoveryRun(
        source=source, params=params, status="failed", error=str(exc), triggered_by=user_id,
        started_at=_now(), finished_at=_now(), tokens_left=getattr(provider, "tokens_left", None),
    )
    db.add(run)
    db.flush()
    record_usage(db, source, getattr(provider, "usage", []), run.id)
    db.add(AuditLog(user_id=user_id, action="discovery.failed", detail={"source": source, "error": str(exc)}))
    db.commit()
    return run


def request_params(request: DiscoveryRequest) -> dict:
    f = request.finder
    finder = {k: (str(v) if v is not None else None) for k, v in f.__dict__.items() if v is not None}
    return {
        "mode": request.mode, "categories": request.categories, "category_ids": request.category_ids,
        "keyword": request.keyword, "max_products": request.max_products, "finder": finder,
    }


def run_discovery(db: Session, source: str, request: DiscoveryRequest, user_id: str | None = None) -> DiscoveryRun:
    params = request_params(request)
    provider = get_provider(source)
    try:
        result: DiscoveryResult = provider.discover(request)
    except ProviderError as exc:
        return _failed_run(db, source, params, exc, provider, user_id)
    return ingest_records(db, result.records, source, params, user_id, result.tokens_left, result.notes, result.usage)


def refresh_products(db: Session, source: str, product_ids: list[int] | None = None, limit: int = 100,
                     user_id: str | None = None) -> DiscoveryRun:
    """Fetch new observations for already-tracked products. History grows; nothing is overwritten."""
    stmt = select(Product).where(Product.status != "rejected")
    stmt = stmt.where(Product.is_simulated.is_(source == "demo"))
    if source != "demo":
        stmt = stmt.where(Product.data_source == source)
    if product_ids:
        stmt = stmt.where(Product.id.in_(product_ids))
    # Oldest-updated first, so repeated refreshes rotate through everything
    products = list(db.scalars(stmt.order_by(Product.last_updated_at.asc()).limit(limit)))
    params = {"mode": "refresh", "product_ids": product_ids, "limit": limit}
    provider = get_provider(source)
    if not products:
        return ingest_records(db, [], source, params, user_id, notes=["No tracked products to refresh for this source"])
    try:
        result = provider.refresh([p.asin for p in products])
    except ProviderError as exc:
        return _failed_run(db, source, params, exc, provider, user_id)
    return ingest_records(db, result.records, source, params, user_id, result.tokens_left, result.notes, result.usage, refresh=True)


def load_categories(db: Session, source: str, parent_id: str | None) -> list[ProductCategory]:
    """Fetch one level of the category tree from a provider and store it."""
    provider = get_provider(source)
    records = provider.categories(parent_id)
    record_usage(db, source, getattr(provider, "usage", []), None)
    parent = None
    if parent_id is not None:
        parent = db.scalar(select(ProductCategory).where(ProductCategory.source == source, ProductCategory.external_id == parent_id))
    out = []
    for r in records:
        cat = db.scalar(select(ProductCategory).where(ProductCategory.source == source, ProductCategory.external_id == r.external_id))
        if cat is None:
            cat = ProductCategory(source=source, external_id=r.external_id)
            db.add(cat)
        cat.name = r.name
        cat.parent_external_id = r.parent_external_id
        cat.has_children = r.has_children
        cat.product_count = r.product_count
        cat.is_simulated = r.is_simulated
        cat.path = f"{parent.path} › {r.name}" if parent is not None and parent.path else (f"{parent.name} › {r.name}" if parent is not None else r.name)
        cat.updated_at = _now()
        out.append(cat)
    db.commit()
    return out


def rescreen_all(db: Session, filters: ScreeningFilters) -> int:
    count = 0
    for product in db.scalars(select(Product)):
        screen_product(db, product, filters)
        count += 1
    db.commit()
    from app.services.scoring import recalculate_all

    recalculate_all(db)
    return count
