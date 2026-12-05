"""Loading and saving the fee schedule and saved profit calculations."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FeeSchedule, InvestmentProfile, Product, ProfitCalculation
from app.services.fees import CHANNEL_LABELS, default_schedule


def get_schedule_row(db: Session) -> FeeSchedule:
    row = db.scalar(select(FeeSchedule).where(FeeSchedule.marketplace == "IN"))
    if row is None:
        data = default_schedule()
        row = FeeSchedule(marketplace="IN", data=data, status=data["status"], updated_by="system-default")
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def load_schedule(db: Session) -> dict:
    row = get_schedule_row(db)
    return {**row.data, "status": row.status}


def latest_calcs(db: Session) -> dict[int, dict]:
    """Latest saved calculation per product, as {product_id: {margin_pct, channel, channel_label}}."""
    out: dict[int, dict] = {}
    rows = db.scalars(select(ProfitCalculation).where(ProfitCalculation.product_id.is_not(None))
                      .order_by(ProfitCalculation.product_id, ProfitCalculation.created_at, ProfitCalculation.id))
    for c in rows:
        out[c.product_id] = {"margin_pct": float(c.margin_pct), "channel": c.channel,
                             "channel_label": CHANNEL_LABELS.get(c.channel, c.channel), "id": c.id}
    return out


def latest_profile(db: Session) -> InvestmentProfile | None:
    return db.scalar(select(InvestmentProfile).order_by(InvestmentProfile.updated_at.desc()).limit(1))


def defaults_for_product(p: Product | None, profile: InvestmentProfile | None) -> dict:
    """Starting inputs for the calculator. Purchase cost starts at 30% of price (an assumption, clearly labelled)."""
    price = float(p.current_price) if p is not None and p.current_price is not None else 599.0
    d = {
        "selling_price": price,
        "purchase_cost": round(price * 0.30, 2),
        "category": p.category if p else None,
        "weight_grams": p.weight_grams if p else None,
        "length_cm": float(p.length_cm) if p is not None and p.length_cm is not None else None,
        "width_cm": float(p.width_cm) if p is not None and p.width_cm is not None else None,
        "height_cm": float(p.height_cm) if p is not None and p.height_cm is not None else None,
        "target_margin_pct": float(profile.target_margin_pct) if profile else 20.0,
        "budget": float(profile.budget_inr) if profile else 75000.0,
    }
    return d
