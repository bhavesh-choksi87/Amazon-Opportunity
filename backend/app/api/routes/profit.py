"""Profitability: the Amazon fee schedule, the profit calculator, and saved calculations."""
from __future__ import annotations

from dataclasses import fields
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, get_current_user
from app.core.db import get_db
from app.integrations.base import ProviderError
from app.integrations.sp_api import SpApiProvider
from app.models import AuditLog, Product, ProfitCalculation
from app.services.fees import default_schedule, validate_schedule
from app.services.profit import ProfitInputs, full_analysis
from app.services.profit_store import (
    defaults_for_product,
    get_schedule_row,
    latest_profile,
    load_schedule,
)
from app.services.scoring import recalculate_all

router = APIRouter(prefix="/api", tags=["profitability"])


class FeeOverrides(BaseModel):
    referral_pct: float | None = Field(None, ge=0, le=50)
    closing: float | None = Field(None, ge=0)
    weight_handling: float | None = Field(None, ge=0)
    pick_pack: float | None = Field(None, ge=0)
    storage: float | None = Field(None, ge=0)


class ProfitIn(BaseModel):
    selling_price: float = Field(..., gt=0, le=1_000_000)
    purchase_cost: float = Field(..., ge=0)
    category: str | None = None
    channel: Literal["fba", "easy_ship", "self_ship"] = "easy_ship"
    zone: Literal["local", "regional", "national"] = "regional"
    product_gst_pct: float = Field(18.0, ge=0, le=40)
    purchase_gst_pct: float = Field(18.0, ge=0, le=40)
    itc_claimable: bool = True
    inbound_transport: float = Field(10.0, ge=0)
    packaging: float = Field(12.0, ge=0)
    labelling: float = Field(2.0, ge=0)
    weight_grams: float | None = Field(None, gt=0)
    length_cm: float | None = Field(None, gt=0)
    width_cm: float | None = Field(None, gt=0)
    height_cm: float | None = Field(None, gt=0)
    storage_months: float = Field(1.0, ge=0, le=24)
    peak_season: bool = False
    self_ship_courier_cost: float | None = Field(None, ge=0)
    ads_per_order: float | None = Field(None, ge=0)
    return_rate_pct: float = Field(5.0, ge=0, le=100)
    return_cost_each: float | None = Field(None, ge=0)
    damage_rate_pct: float = Field(2.0, ge=0, le=100)
    other_costs: float = Field(0.0, ge=0)
    monthly_units: float = Field(100.0, ge=0)
    order_quantity: int = Field(200, ge=0, le=1_000_000)
    launch_costs: float = Field(5000.0, ge=0)
    fixed_monthly_costs: float = Field(0.0, ge=0)
    target_margin_pct: float = Field(20.0, ge=0, le=100)
    budget: float | None = Field(None, ge=0)
    fee_overrides: FeeOverrides = FeeOverrides()

    def to_inputs(self) -> ProfitInputs:
        names = {f.name for f in fields(ProfitInputs)}
        d = self.model_dump()
        d["fee_overrides"] = {k: v for k, v in d["fee_overrides"].items() if v is not None}
        return ProfitInputs(**{k: v for k, v in d.items() if k in names})


class AmazonFeesIn(BaseModel):
    product_id: int | None = None
    asin: str | None = Field(None, min_length=10, max_length=10)
    selling_price: float = Field(..., gt=0, le=1_000_000)
    channel: Literal["fba", "easy_ship", "self_ship"] = "easy_ship"


class SaveIn(ProfitIn):
    name: str | None = Field(None, max_length=200)


class FeeScheduleIn(BaseModel):
    data: dict
    status: Literal["estimate", "verified"] = "estimate"
    verified_note: str | None = Field(None, max_length=500)


def _schedule_out(row) -> dict:
    return {"data": row.data, "status": row.status, "updated_at": row.updated_at, "updated_by": row.updated_by}


@router.get("/fees")
def get_fees(db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    return _schedule_out(get_schedule_row(db))


@router.put("/fees")
def put_fees(body: FeeScheduleIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    errs = validate_schedule(body.data)
    if errs:
        raise HTTPException(422, "; ".join(errs))
    row = get_schedule_row(db)
    data = dict(body.data)
    data["status"] = body.status
    if body.status == "verified":
        data["verified_at"] = datetime.now(timezone.utc).isoformat()
        data["verified_note"] = body.verified_note
    else:
        data["verified_at"], data["verified_note"] = None, None
    row.data, row.status, row.updated_by = data, body.status, user.id
    db.add(AuditLog(user_id=user.id, action="fees.update", detail={"status": body.status}))
    db.commit()
    recalculate_all(db)
    db.refresh(row)
    return _schedule_out(row)


@router.post("/fees/reset")
def reset_fees(db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    row = get_schedule_row(db)
    data = default_schedule()
    row.data, row.status, row.updated_by = data, data["status"], user.id
    db.add(AuditLog(user_id=user.id, action="fees.reset", detail={}))
    db.commit()
    recalculate_all(db)
    db.refresh(row)
    return _schedule_out(row)


@router.get("/profit/defaults")
def profit_defaults(product_id: int | None = Query(None), db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    p = db.get(Product, product_id) if product_id else None
    if product_id and p is None:
        raise HTTPException(404, "Product not found")
    d = ProfitIn(**defaults_for_product(p, latest_profile(db))).model_dump()
    return {"inputs": d, "assumed": ["purchase_cost"],
            "note": "Purchase cost starts at 30% of the price (middle of the brief's 20-35% band). Replace it with your supplier's quote."}


@router.post("/profit/calculate")
def calculate(body: ProfitIn, db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    return full_analysis(body.to_inputs(), load_schedule(db))


def _calc_out(c: ProfitCalculation) -> dict:
    return {"id": c.id, "product_id": c.product_id, "name": c.name, "created_at": c.created_at, "channel": c.channel,
            "contribution": c.contribution, "margin_pct": c.margin_pct, "fees_status": c.fees_status,
            "inputs": c.inputs, "summary": c.summary}


@router.get("/products/{product_id}/profit")
def product_profit(product_id: int, db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    p = db.get(Product, product_id)
    if p is None:
        raise HTTPException(404, "Product not found")
    saved = list(db.scalars(select(ProfitCalculation).where(ProfitCalculation.product_id == p.id)
                            .order_by(ProfitCalculation.created_at.desc(), ProfitCalculation.id.desc())))
    if saved:
        inputs = saved[0].inputs
    else:
        inputs = ProfitIn(**defaults_for_product(p, latest_profile(db))).model_dump()
    analysis = full_analysis(ProfitIn(**inputs).to_inputs(), load_schedule(db))
    return {"saved": [_calc_out(c) for c in saved], "uses_saved_inputs": bool(saved), "analysis": analysis}


@router.post("/products/{product_id}/profit")
def save_product_profit(product_id: int, body: SaveIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    p = db.get(Product, product_id)
    if p is None:
        raise HTTPException(404, "Product not found")
    analysis = full_analysis(body.to_inputs(), load_schedule(db))
    r = analysis["result"]
    inputs = body.model_dump(exclude={"name"})
    c = ProfitCalculation(
        product_id=p.id, user_id=user.id, name=body.name, inputs=inputs, channel=r["channel"],
        contribution=Decimal(str(r["contribution"])), margin_pct=Decimal(str(r["margin_pct"])),
        fees_status=analysis["fees_status"],
        summary={k: r[k] for k in ("selling_price", "landed_cost", "amazon_fees", "contribution", "margin_pct",
                                   "monthly_contribution", "working_capital", "break_even_price", "meets_target")},
    )
    db.add(c)
    db.add(AuditLog(user_id=user.id, action="profit.save", detail={"product_id": p.id, "margin_pct": r["margin_pct"]}))
    db.commit()
    recalculate_all(db)  # the score now uses these costs
    db.refresh(p)
    return {"saved": _calc_out(c), "analysis": analysis, "opportunity_score": p.opportunity_score}


@router.delete("/profit/{calc_id}")
def delete_calc(calc_id: int, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    c = db.get(ProfitCalculation, calc_id)
    if c is None:
        raise HTTPException(404, "Calculation not found")
    db.delete(c)
    db.add(AuditLog(user_id=user.id, action="profit.delete", detail={"id": calc_id}))
    db.commit()
    recalculate_all(db)
    return {"deleted": calc_id}


@router.get("/profit/saved")
def list_saved(db: Session = Depends(get_db), _user: CurrentUser = Depends(get_current_user)):
    rows = db.execute(select(ProfitCalculation, Product.title, Product.asin, Product.is_simulated)
                      .join(Product, Product.id == ProfitCalculation.product_id, isouter=True)
                      .order_by(ProfitCalculation.created_at.desc()).limit(200)).all()
    return [{**_calc_out(c), "product_title": t, "asin": a, "is_simulated": s} for c, t, a, s in rows]


@router.post("/profit/amazon-fees")
def amazon_fee_estimate(body: AmazonFeesIn, db: Session = Depends(get_db), user: CurrentUser = Depends(get_current_user)):
    """Amazon's own fee estimate for an ASIN at a price, via SP-API (getMyFeesEstimateForASIN).

    Returns calculator overrides so the profit calculator can use Amazon's figures instead of the
    estimated fee schedule. Off (available=false) until SP-API credentials are set.
    """
    provider = SpApiProvider()
    if not provider.is_configured():
        return {"available": False, "reason": "Amazon SP-API is not connected. Set the SP-API keys on the backend (see SP_API_SETUP.md)."}
    asin = (body.asin or "").strip().upper() or None
    if asin is None and body.product_id is not None:
        p = db.get(Product, body.product_id)
        if p is None:
            raise HTTPException(404, "Product not found")
        if p.is_simulated:
            return {"available": False, "reason": "This is a simulated demo product, so Amazon has no fees for it."}
        asin = p.asin
    if not asin:
        raise HTTPException(422, "Give a product or an ASIN")
    try:
        est = provider.fee_estimate(asin, body.selling_price, fba=body.channel == "fba")
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc
    note = "Amazon's estimate for this ASIN and price (before GST)."
    if body.channel != "fba":
        note += " For Easy Ship and Self Ship it covers referral and closing fees only; delivery fees still come from your fee schedule."
    db.add(AuditLog(user_id=user.id, action="profit.amazon_fees", detail={"asin": asin, "price": body.selling_price, "channel": body.channel}))
    db.commit()
    return {"available": True, "asin": asin, "channel": body.channel, "selling_price": body.selling_price, "note": note, **est}
