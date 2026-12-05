"""Phase 5: review intelligence, AI recommendations and AI investment reports (Claude)."""
from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.integrations.base import ProviderError
from app.models import AIRun, AuditLog, Product, Review, ReviewDataset
from app.services import advisor, reviews

router = APIRouter(prefix="/api", tags=["ai"])

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def require_ai(settings: Settings = Depends(get_settings)) -> Settings:
    if not settings.ai_enabled:
        raise HTTPException(503, "AI is switched off: add ANTHROPIC_API_KEY to the backend .env file and restart. "
                                 "Nothing is generated without it.")
    return settings


def run_out(r: AIRun | None) -> dict | None:
    if r is None:
        return None
    return {"id": r.id, "kind": r.kind, "product_id": r.product_id, "dataset_id": r.dataset_id, "created_at": r.created_at,
            "model": r.model, "status": r.status, "error": r.error, "output": r.output, "facts": r.facts,
            "input_tokens": r.input_tokens, "output_tokens": r.output_tokens, "used_simulated_data": r.used_simulated_data}


@router.get("/ai/status")
def ai_status(settings: Settings = Depends(get_settings), db: Session = Depends(get_db), _u: CurrentUser = Depends(get_current_user)):
    rows = db.execute(select(func.count(AIRun.id), func.sum(AIRun.input_tokens), func.sum(AIRun.output_tokens))).one()
    return {"enabled": settings.ai_enabled, "model": settings.ai_model, "effort": settings.ai_effort,
            "runs": rows[0] or 0, "input_tokens": rows[1] or 0, "output_tokens": rows[2] or 0,
            "setup": "Set ANTHROPIC_API_KEY in backend/.env (create a key at https://platform.claude.com), then restart the backend."}


# ---------- review datasets ----------

def dataset_out(db: Session, d: ReviewDataset, with_reviews: bool = False) -> dict:
    p = db.get(Product, d.product_id) if d.product_id else None
    latest = db.scalar(select(AIRun).where(AIRun.dataset_id == d.id).order_by(AIRun.created_at.desc()).limit(1))
    out = {"id": d.id, "product_id": d.product_id, "product_title": p.title if p else None,
           "product_simulated": p.is_simulated if p else None, "name": d.name, "source": d.source,
           "source_date": d.source_date, "filename": d.filename, "uploaded_at": d.uploaded_at,
           "review_count": d.review_count, "positive_count": d.positive_count, "critical_count": d.critical_count,
           "unrated_count": d.unrated_count, "avg_rating": d.avg_rating, "first_review_at": d.first_review_at,
           "last_review_at": d.last_review_at, "latest_analysis": run_out(latest) if with_reviews else (
               {"id": latest.id, "status": latest.status, "created_at": latest.created_at} if latest else None)}
    if with_reviews:
        out["reviews"] = [{"id": r.id, "rating": r.rating, "title": r.title, "body": r.body, "review_date": r.review_date,
                           "verified": r.verified} for r in d.reviews[:1000]]
    return out


@router.post("/reviews/datasets")
async def upload_reviews(
    file: UploadFile = File(...), name: str = Form(..., max_length=200), source: str = Form(..., min_length=3, max_length=300),
    source_date: date | None = Form(None), product_id: int | None = Form(None),
    db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user),
):
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File is larger than 10 MB")
    try:
        d = reviews.create_dataset(db, filename=file.filename or "upload.csv", content=content, name=name, source=source,
                                   source_date=datetime.combine(source_date, datetime.min.time(), timezone.utc) if source_date else None,
                                   product_id=product_id, user_id=user.id)
    except ProviderError as e:
        raise HTTPException(422, str(e)) from e
    db.add(AuditLog(user_id=user.id, action="reviews.upload", detail={"dataset_id": d.id, "rows": d.review_count}))
    db.commit()
    return dataset_out(db, d)


@router.get("/reviews/datasets")
def list_datasets(product_id: int | None = None, db: Session = Depends(get_db), _u: CurrentUser = Depends(get_current_user)):
    q = select(ReviewDataset).order_by(ReviewDataset.uploaded_at.desc())
    if product_id is not None:
        q = q.where(ReviewDataset.product_id == product_id)
    return [dataset_out(db, d) for d in db.scalars(q)]


@router.get("/reviews/datasets/{dataset_id}")
def get_dataset(dataset_id: int, db: Session = Depends(get_db), _u: CurrentUser = Depends(get_current_user)):
    d = db.get(ReviewDataset, dataset_id)
    if d is None:
        raise HTTPException(404, "Review file not found")
    return dataset_out(db, d, with_reviews=True)


@router.delete("/reviews/datasets/{dataset_id}")
def delete_dataset(dataset_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    d = db.get(ReviewDataset, dataset_id)
    if d is None:
        raise HTTPException(404, "Review file not found")
    db.delete(d)
    db.add(AuditLog(user_id=user.id, action="reviews.delete", detail={"dataset_id": dataset_id}))
    db.commit()
    return {"deleted": dataset_id}


@router.post("/reviews/datasets/{dataset_id}/analyse")
def analyse_dataset(dataset_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user),
                    _s: Settings = Depends(require_ai)):
    d = db.get(ReviewDataset, dataset_id)
    if d is None:
        raise HTTPException(404, "Review file not found")
    if not db.scalar(select(func.count(Review.id)).where(Review.dataset_id == d.id)):
        raise HTTPException(422, "This file has no reviews")
    run = reviews.analyse_dataset(db, d, user.id)
    db.add(AuditLog(user_id=user.id, action="ai.review_analysis", detail={"dataset_id": d.id, "run_id": run.id, "status": run.status}))
    db.commit()
    return run_out(run)


# ---------- recommendations ----------

class RecommendIn(BaseModel):
    budget: float | None = Field(None, gt=0, le=10_000_000)
    notes: str | None = Field(None, max_length=1000)


@router.get("/ai/candidates")
def ai_candidates(db: Session = Depends(get_db), _u: CurrentUser = Depends(get_current_user)):
    """The shortlist the assistant would consider (no AI involved)."""
    return [{"id": p.id, "title": p.title, "category": p.category, "subcategory": p.subcategory, "score": p.opportunity_score,
             "confidence": p.score_confidence, "competition": p.competition_level, "is_simulated": p.is_simulated}
            for p in advisor.candidates(db)]


@router.post("/ai/recommendations")
def make_recommendations(body: RecommendIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user),
                         _s: Settings = Depends(require_ai)):
    run = advisor.recommend(db, user.id, body.budget, body.notes)
    db.add(AuditLog(user_id=user.id, action="ai.recommendation", detail={"run_id": run.id, "status": run.status}))
    db.commit()
    return run_out(run)


@router.get("/ai/recommendations")
def list_recommendations(db: Session = Depends(get_db), _u: CurrentUser = Depends(get_current_user)):
    rows = db.scalars(select(AIRun).where(AIRun.kind == "recommendation").order_by(AIRun.created_at.desc()).limit(20))
    return [run_out(r) for r in rows]


# ---------- investment reports ----------

@router.post("/products/{product_id}/ai-report")
def make_report(product_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user),
                _s: Settings = Depends(require_ai)):
    p = db.get(Product, product_id)
    if p is None:
        raise HTTPException(404, "Product not found")
    run = advisor.investment_report(db, p, user.id)
    db.add(AuditLog(user_id=user.id, action="ai.investment_report", detail={"product_id": p.id, "run_id": run.id, "status": run.status}))
    db.commit()
    return run_out(run)


@router.get("/products/{product_id}/ai-reports")
def list_reports(product_id: int, db: Session = Depends(get_db), _u: CurrentUser = Depends(get_current_user)):
    rows = db.scalars(select(AIRun).where(AIRun.kind == "investment_report", AIRun.product_id == product_id)
                      .order_by(AIRun.created_at.desc()).limit(10))
    return [run_out(r) for r in rows]


@router.get("/ai/reports")
def all_reports(db: Session = Depends(get_db), _u: CurrentUser = Depends(get_current_user)):
    rows = db.execute(select(AIRun, Product.title).join(Product, Product.id == AIRun.product_id)
                      .where(AIRun.kind == "investment_report").order_by(AIRun.created_at.desc()).limit(50)).all()
    return [{**run_out(r), "product_title": t} for r, t in rows]
