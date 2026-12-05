from collections import Counter

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.products import to_out
from app.core.auth import CurrentUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.integrations.keepa import KeepaProvider
from app.models import DiscoveryRun, InvestmentProfile, Product
from app.schemas.api import CategoryCount, DashboardOut, DiscoveryRunOut, ProfileIn, ProfileOut
from app.services.discovery import rescreen_all
from app.services.screening import ScreeningFilters

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(
    db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user), settings: Settings = Depends(get_settings)
):
    all_products = list(db.scalars(select(Product)))
    status_counts = Counter(p.status for p in all_products)
    products = [p for p in all_products if p.status != "rejected"]  # rejected products drop out of the overview
    cats: dict[str, list[int]] = {}
    flags: Counter[str] = Counter()
    for p in products:
        c = cats.setdefault(p.category or "Uncategorised", [0, 0])
        c[0] += 1
        c[1] += int(p.passes_filters)
        flags.update(p.risk_flags or [])

    improvers = sorted(
        (p for p in products if p.sales_rank and p.previous_sales_rank and p.previous_sales_rank > p.sales_rank),
        key=lambda p: (p.previous_sales_rank - p.sales_rank) / p.previous_sales_rank,
        reverse=True,
    )[:5]
    candidates = sorted((p for p in products if p.passes_filters),
                        key=lambda p: (-(p.opportunity_score or -1), p.sales_rank or 10**9))[:8]
    last_run = db.scalar(select(DiscoveryRun).order_by(DiscoveryRun.started_at.desc()).limit(1))
    return DashboardOut(
        total_products=len(products),
        passing_filters=sum(p.passes_filters for p in products),
        simulated_products=sum(p.is_simulated for p in products),
        live_products=sum(not p.is_simulated for p in products),
        categories=[CategoryCount(category=k, total=v[0], passing=v[1]) for k, v in sorted(cats.items())],
        top_rank_improvers=[to_out(p) for p in improvers],
        top_candidates=[to_out(p) for p in candidates],
        flag_counts=dict(flags.most_common()),
        status_counts=dict(status_counts),
        last_run=DiscoveryRunOut.model_validate(last_run) if last_run else None,
        demo_mode=user.demo_mode,
        auth_enabled=settings.auth_enabled,
        keepa_configured=KeepaProvider().is_configured(),
    )


def _get_profile(db: Session, user_id: str) -> InvestmentProfile:
    profile = db.scalar(select(InvestmentProfile).where(InvestmentProfile.user_id == user_id))
    if profile is None:
        profile = InvestmentProfile(user_id=user_id, preferred_categories=[])
        db.add(profile)
        db.commit()
    return profile


@router.get("/profile", response_model=ProfileOut)
def get_profile(db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    return _get_profile(db, user.id)


@router.put("/profile", response_model=ProfileOut)
def put_profile(body: ProfileIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    if body.min_price_inr > body.max_price_inr:
        from fastapi import HTTPException

        raise HTTPException(422, "Minimum price must not exceed maximum price")
    profile = _get_profile(db, user.id)
    for k, v in body.model_dump().items():
        setattr(profile, k, v)
    db.commit()
    # Re-screen products with the updated price and weight limits
    rescreen_all(db, ScreeningFilters(min_price=body.min_price_inr, max_price=body.max_price_inr, max_weight_grams=body.max_weight_grams))
    return profile
