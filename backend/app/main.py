import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    ai,
    analytics,
    auth,
    dashboard,
    discovery,
    products,
    profit,
    suppliers,
)
from app.core.config import get_settings

logging.basicConfig(level=logging.INFO)
settings = get_settings()



@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.migrate_on_start:
        from app.core.migrate import upgrade_to_head

        upgrade_to_head()
    from app.core.migrate import startup_lock

    with startup_lock():  # instances start together after a deploy: let one seed, the rest find it done
        seed_demo()
        rescore_if_formula_changed()
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def no_store(request, call_next):
    """API answers are personal and change often: never let a CDN or browser cache them."""
    response = await call_next(request)
    response.headers.setdefault("Cache-Control", "no-store")
    return response


app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(products.router)
app.include_router(discovery.router)
app.include_router(analytics.router)
app.include_router(profit.router)
app.include_router(ai.router)
app.include_router(suppliers.router)


def seed_demo() -> None:
    if not settings.seed_demo_data:
        return
    from sqlalchemy import func, select

    from app.core.db import SessionLocal
    from app.integrations.base import DiscoveryRequest
    from app.models import Product, ProductCategory
    from app.services.discovery import load_categories, run_discovery

    with SessionLocal() as db:
        if (db.scalar(select(func.count()).select_from(Product)) or 0) == 0:
            run_discovery(db, "demo", DiscoveryRequest(max_products=500), user_id="system-seed")
        if db.scalar(select(func.count()).select_from(Product).where(Product.opportunity_score.is_(None))):
            from app.services.scoring import recalculate_all

            recalculate_all(db)
        if not db.scalar(select(func.count()).select_from(ProductCategory).where(ProductCategory.source == "demo")):
            for root in load_categories(db, "demo", None):
                load_categories(db, "demo", root.external_id)
        from app.services.suppliers import seed_demo_suppliers

        if seed_demo_suppliers(db):  # only on a database with no suppliers at all
            from app.services.scoring import recalculate_all

            recalculate_all(db)


def rescore_if_formula_changed() -> None:
    """When the scoring formula version changes (e.g. v1 -> v2 in Phase 4), recalculate every product once."""
    from sqlalchemy import select

    from app.core.db import SessionLocal
    from app.models import Product, ProductScore
    from app.services.scoring import VERSION, recalculate_all

    with SessionLocal() as db:
        if not db.scalar(select(Product.id).limit(1)):
            return
        latest = db.scalar(select(ProductScore.version).order_by(ProductScore.calculated_at.desc()).limit(1))
        if latest != VERSION:
            recalculate_all(db)
