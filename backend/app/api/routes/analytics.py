from collections import defaultdict
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.routes.products import to_out
from app.core.auth import CurrentUser, get_current_user
from app.core.db import get_db
from app.integrations.base import DiscoveryRequest, ProviderError
from app.models import AuditLog, CompetitorAnalysis, Product, ProductScore, SearchTrendPoint
from app.schemas.api import (
    AnalysisOut,
    CompetitionOut,
    CompetitorRowOut,
    DiscoveryRunOut,
    HotItemOut,
    HotListOut,
    HotOut,
    ScoreOut,
    ScorePoint,
    SearchInterestOut,
    TrendKeywordOut,
    TrendPointOut,
)
from app.services.discovery import run_discovery
from app.services.hot import LISTS, hot_lists
from app.services.scoring import recalculate_all, search_interest_change
from app.services.search_trends import import_trends
from app.services.trends import points_from_snapshots, trend_summary, window_trend

router = APIRouter(prefix="/api", tags=["analytics"])

SHORTLIST = ("investigating", "sample_requested", "watchlist")


def competition_out(db: Session, ca: CompetitorAnalysis | None, with_competitors: bool) -> CompetitionOut | None:
    if ca is None:
        return None
    out = CompetitionOut.model_validate(ca)
    if with_competitors and ca.competitor_ids:
        comps = db.scalars(select(Product).where(Product.id.in_(ca.competitor_ids)))
        out.competitors = sorted((to_out(p) for p in comps), key=lambda p: p.sales_rank or 10**9)
    return out


@router.get("/products/{product_id}/analysis", response_model=AnalysisOut)
def product_analysis(product_id: int, db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    p = db.get(Product, product_id)
    if p is None:
        raise HTTPException(404, "Product not found")
    scores = list(db.scalars(select(ProductScore).where(ProductScore.product_id == p.id).order_by(ProductScore.calculated_at)))
    ca = db.scalar(select(CompetitorAnalysis).where(CompetitorAnalysis.product_id == p.id))
    interest = []
    if p.trend_keyword:
        rows = list(db.scalars(select(SearchTrendPoint).where(func.lower(SearchTrendPoint.keyword) == p.trend_keyword.lower())
                               .order_by(SearchTrendPoint.period_start)))
        by_geo = defaultdict(list)
        for r in rows:
            by_geo[r.geo].append(r)
        for geo, pts in by_geo.items():
            interest.append(SearchInterestOut(
                keyword=p.trend_keyword, geo=geo,
                points=[TrendPointOut(period_start=r.period_start, value=r.value) for r in pts],
                change_pct=search_interest_change([(r.period_start, r.value) for r in pts]),
            ))
    return AnalysisOut(
        score=ScoreOut.model_validate(scores[-1]) if scores else None,
        score_history=[ScorePoint(calculated_at=s.calculated_at, total=s.total, confidence=s.confidence) for s in scores],
        competition=competition_out(db, ca, True),
        trends=trend_summary(points_from_snapshots(p.snapshots)),
        search_interest=interest,
    )


@router.post("/products/{product_id}/competitors/fetch", response_model=DiscoveryRunOut)
def fetch_competitors(product_id: int, max_products: int = Query(30, ge=1, le=100),
                      db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Pull the best sellers of this product's own category, so it has more competitors to compare with."""
    p = db.get(Product, product_id)
    if p is None:
        raise HTTPException(404, "Product not found")
    source = "demo" if p.is_simulated else p.data_source
    if source not in ("keepa", "demo"):
        raise HTTPException(400, "Competitors can only be fetched for Keepa or demo products. Import a file with competitors instead.")
    if not p.category_external_id:
        raise HTTPException(400, "This product has no category ID to look up best sellers for.")
    req = DiscoveryRequest(mode="bestsellers", category_ids=[p.category_external_id], max_products=max_products)
    if source == "demo":
        # demo competitors: the whole simulated category
        req.category_ids = [p.category_external_id.split("/")[0]]
    return run_discovery(db, source, req, user.id)


@router.get("/hot", response_model=HotOut)
def hot(days: int = 30, limit: int = Query(10, ge=1, le=50), include_simulated: bool = True,
        db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    if days not in (1, 7, 30, 90, 180):
        raise HTTPException(422, "days must be one of 1, 7, 30, 90, 180")
    stmt = select(Product).where(Product.status != "rejected")
    if not include_simulated:
        stmt = stmt.where(Product.is_simulated.is_(False))
    products = list(db.scalars(stmt))
    lists = hot_lists(products, days, limit)
    enough = sum(1 for p in products if window_trend(points_from_snapshots(p.snapshots), days).direction != "insufficient")
    return HotOut(
        days=days,
        products_considered=len(products),
        products_with_enough_data=enough,
        lists=[HotListOut(key=k, title=LISTS[k][0], description=LISTS[k][1],
                          items=[HotItemOut(product=to_out(i.product), trend=i.trend.to_dict()) for i in v])
               for k, v in lists.items()],
    )


@router.get("/competitors", response_model=list[CompetitorRowOut])
def competitors_overview(scope: Literal["shortlisted", "all"] = "shortlisted",
                         db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    stmt = select(Product)
    stmt = stmt.where(Product.status.in_(SHORTLIST)) if scope == "shortlisted" else stmt.where(Product.status != "rejected")
    products = list(db.scalars(stmt.order_by(Product.opportunity_score.desc().nulls_last())))
    cas = {c.product_id: c for c in db.scalars(select(CompetitorAnalysis).where(CompetitorAnalysis.product_id.in_([p.id for p in products])))}
    return [CompetitorRowOut(product=to_out(p), competition=competition_out(db, cas.get(p.id), False)) for p in products]


@router.post("/scores/recalculate")
def recalc(db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    n = recalculate_all(db)
    db.add(AuditLog(user_id=user.id, action="scores.recalculate", detail={"products": n}))
    db.commit()
    return {"scored": n}


@router.post("/trends/import")
async def trends_import(file: UploadFile = File(...), db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(413, "File too large (max 5 MB)")
    try:
        counts = import_trends(db, content)
    except ProviderError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.add(AuditLog(user_id=user.id, action="trends.import", detail={"file": file.filename, "series": counts}))
    db.commit()
    recalculate_all(db)
    return {"imported": counts}


@router.get("/trends/keywords", response_model=list[TrendKeywordOut])
def trend_keywords(db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    rows = db.execute(select(SearchTrendPoint.keyword, SearchTrendPoint.geo, func.count(), func.min(SearchTrendPoint.period_start),
                             func.max(SearchTrendPoint.period_start)).group_by(SearchTrendPoint.keyword, SearchTrendPoint.geo)).all()
    linked = dict(db.execute(select(func.lower(Product.trend_keyword), func.count()).where(Product.trend_keyword.is_not(None))
                             .group_by(func.lower(Product.trend_keyword))).all())
    return [TrendKeywordOut(keyword=k, geo=g, points=n, first=a, last=b, linked_products=linked.get(k.lower(), 0)) for k, g, n, a, b in rows]
