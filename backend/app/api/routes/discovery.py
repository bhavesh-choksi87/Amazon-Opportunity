from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, get_current_user
from app.core.db import get_db
from app.integrations.base import DiscoveryRequest, FinderFilters, ProviderError
from app.integrations.categories import PREFERRED_CATEGORIES
from app.integrations.file_import import parse_file
from app.integrations.registry import DISCOVERY_SOURCES, list_sources
from app.models import ApiUsage, DiscoveryRun, Product, ProductCategory
from app.schemas.api import (
    CategoryLoadIn,
    CategoryOut,
    DiscoveryRunIn,
    DiscoveryRunOut,
    ImportResultOut,
    RefreshIn,
    SourceOut,
    UsageDay,
    UsageOut,
)
from app.services.categories import descendant_ids
from app.services.discovery import (
    ingest_records,
    load_categories,
    refresh_products,
    run_discovery,
)

router = APIRouter(prefix="/api", tags=["discovery"])

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


@router.get("/sources", response_model=list[SourceOut])
def sources(_user: CurrentUser = Depends(get_current_user)):
    return [SourceOut(**s.__dict__) for s in list_sources()]


@router.get("/discovery/categories", response_model=list[str])
def preferred_categories(_user: CurrentUser = Depends(get_current_user)):
    return list(PREFERRED_CATEGORIES)


@router.post("/discovery/run", response_model=DiscoveryRunOut)
def start_run(body: DiscoveryRunIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    if body.source not in DISCOVERY_SOURCES:
        raise HTTPException(400, f"Source '{body.source}' cannot run discovery yet")
    if body.mode == "keyword" and not (body.keyword or "").strip():
        raise HTTPException(422, "Keyword search needs a keyword")
    req = DiscoveryRequest(
        mode=body.mode, categories=body.categories, category_ids=body.category_ids,
        keyword=(body.keyword or "").strip() or None, finder=FinderFilters(**body.finder.model_dump()),
        max_products=body.max_products,
    )
    return run_discovery(db, body.source, req, user.id)


@router.post("/discovery/refresh", response_model=DiscoveryRunOut)
def refresh(body: RefreshIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Take a new observation of tracked products, so their history builds up over time."""
    if body.source not in DISCOVERY_SOURCES:
        raise HTTPException(400, f"Source '{body.source}' cannot refresh products")
    return refresh_products(db, body.source, body.product_ids, body.limit, user.id)


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(source: str = "demo", parent_id: str | None = None,
                    db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    stmt = select(ProductCategory).where(ProductCategory.source == source)
    stmt = stmt.where(ProductCategory.parent_external_id.is_(None) if parent_id is None else ProductCategory.parent_external_id == parent_id)
    cats = list(db.scalars(stmt.order_by(ProductCategory.name)))
    counts = dict(db.execute(select(Product.category_external_id, func.count()).group_by(Product.category_external_id)).all())
    out = []
    for c in cats:
        o = CategoryOut.model_validate(c)
        ids = descendant_ids(db, c.external_id)
        o.tracked_products = sum(n for cid, n in counts.items() if cid and (cid in ids or cid.startswith(c.external_id + "/")))
        out.append(o)
    return out


@router.post("/categories/load", response_model=list[CategoryOut])
def load_category_level(body: CategoryLoadIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Fetch one level of the Amazon.in category tree (roots, or children of parent_id) from the provider."""
    if body.source not in {"keepa", "demo"}:
        raise HTTPException(400, f"Source '{body.source}' has no category tree")
    try:
        load_categories(db, body.source, body.parent_id)
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc
    return list_categories(body.source, body.parent_id, db, user)


@router.get("/usage", response_model=list[UsageOut])
def usage(days: int = Query(14, ge=1, le=90), db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    out = []
    for provider in db.scalars(select(ApiUsage.provider).distinct()):
        rows = list(db.scalars(select(ApiUsage).where(ApiUsage.provider == provider, ApiUsage.at >= since).order_by(ApiUsage.at)))
        last = db.scalar(select(ApiUsage).where(ApiUsage.provider == provider).order_by(ApiUsage.at.desc()).limit(1))
        by_day: dict[str, list[int]] = {}
        for r in rows:
            d = by_day.setdefault(r.at.date().isoformat(), [0, 0])
            d[0] += 1
            d[1] += r.tokens_consumed or 0
        out.append(UsageOut(
            provider=provider, tokens_left=last.tokens_left if last else None, last_call_at=last.at if last else None,
            days=[UsageDay(day=k, calls=v[0], tokens_consumed=v[1]) for k, v in sorted(by_day.items())],
        ))
    return out


@router.get("/discovery/runs", response_model=list[DiscoveryRunOut])
def runs(limit: int = 20, db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    return list(db.scalars(select(DiscoveryRun).order_by(DiscoveryRun.started_at.desc()).limit(limit)))


@router.post("/discovery/import", response_model=ImportResultOut)
async def import_file(
    file: UploadFile = File(...), db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)
):
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File too large (max 10 MB)")
    try:
        records, warnings = parse_file(file.filename or "", content)
    except ProviderError as exc:
        raise HTTPException(400, str(exc)) from exc
    run = ingest_records(db, records, "csv_import", {"filename": file.filename}, user.id)
    return ImportResultOut(run=DiscoveryRunOut.model_validate(run), warnings=warnings[:50])
