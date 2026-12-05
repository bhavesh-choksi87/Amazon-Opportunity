"""AI recommendation assistant and investment reports (Claude).

Our code chooses the candidate list, gathers the facts and does every calculation. Claude explains, weighs and
recommends using only those facts. Outputs are stored with the facts (AIRun) and always labelled as AI opinion.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AIRun, CompetitorAnalysis, Product, ProductScore, ProfitCalculation, ReviewDataset
from app.services.ai import AIError, ask_structured
from app.services.profit import full_analysis
from app.services.profit_store import defaults_for_product, latest_profile, load_schedule
from app.services.trends import points_from_snapshots, trend_summary

MAX_PICKS = 5
MAX_CANDIDATES = 20
MAX_PER_SUBCATEGORY = 3

SYSTEM = (
    "You are a careful product-research adviser for a first-time Amazon.in seller based in Mumbai, India, with a small "
    "budget. They want simple, light, non-fragile, non-electronic products priced roughly ₹299-₹999 that they can source "
    "in India. Use ONLY the facts provided. Never invent sales volumes, prices, fees or reviews. Keep three things "
    "separate: OBSERVED data (from Amazon via a data provider), ESTIMATES (our calculations and assumptions) and your "
    "own OPINION. If data is simulated, thin or provisional, say so plainly and lower your confidence. Prefer products "
    "a beginner can win with over the biggest sellers: high demand with crowded, strong competition is often a bad first "
    "product. Write in simple English a non-expert understands. Nothing is ever bought or listed automatically; you "
    "only advise what to investigate next."
)


def _num(x):
    return None if x is None else float(x)


def product_facts(db: Session, p: Product) -> dict:
    """Everything we know about a product, split into observed data and estimates."""
    score = db.scalar(select(ProductScore).where(ProductScore.product_id == p.id).order_by(ProductScore.calculated_at.desc()).limit(1))
    ca = db.scalar(select(CompetitorAnalysis).where(CompetitorAnalysis.product_id == p.id))
    calc = db.scalar(select(ProfitCalculation).where(ProfitCalculation.product_id == p.id)
                     .order_by(ProfitCalculation.created_at.desc(), ProfitCalculation.id.desc()).limit(1))
    profile = latest_profile(db)
    schedule = load_schedule(db)
    from app.api.routes.profit import ProfitIn  # local import avoids a cycle

    inputs = calc.inputs if calc else ProfitIn(**defaults_for_product(p, profile)).model_dump()
    pa = full_analysis(ProfitIn(**inputs).to_inputs(), schedule)
    r = pa["result"]
    tr = trend_summary(points_from_snapshots(p.snapshots))
    w30, w90 = tr["windows"]["30"], tr["windows"]["90"]
    themes = review_theme_facts(db, p.id)
    return {
        "product_id": p.id,
        "title": p.title,
        "category": " › ".join(x for x in (p.category, p.subcategory) if x),
        "data": "SIMULATED demo data, not real Amazon data" if p.is_simulated else f"live data from {p.data_source}",
        "observed": {
            "price_inr": _num(p.current_price), "best_seller_rank": p.sales_rank, "reviews": p.review_count,
            "rating": _num(p.rating), "sellers_on_listing": p.offer_count,
            "bought_past_month_badge": p.estimated_monthly_demand, "badge_source": p.demand_source,
            "weight_g": p.weight_grams, "listed_since": p.listed_since.date().isoformat() if p.listed_since else None,
            "risk_flags": p.risk_flags or [],
            "history_days": tr["history_days"], "readings": tr["observations"],
            "rank_trend_30d": w30["direction"], "rank_trend_90d": w90["direction"],
            "seasonality": tr["seasonality"]["status"],
        },
        "estimates": {
            "opportunity_score": score.total if score else None, "score_confidence": score.confidence if score else None,
            "score_class": score.classification if score else None,
            "score_parts": [{"part": c["label"], "points": c["points"], "max": c["max_points"],
                             "provisional": c["provisional"], "why": c["explanation"]} for c in (score.components if score else [])],
            "competition": ca.difficulty if ca else None,
            "competition_reasons": ca.reasons if ca else [],
            "competitor_count": (ca.metrics or {}).get("competitor_count") if ca else None,
            "profit_costs": "the seller's saved costs" if calc else "ASSUMED costs (purchase at 30% of price); not a supplier quote",
            "amazon_fees": "verified by the seller" if pa["fees_status"] == "verified" else "estimates, not yet verified",
            "channel": r["channel_label"], "contribution_per_unit_inr": r["contribution"], "margin_pct": r["margin_pct"],
            "break_even_price_inr": r["break_even_price"], "break_even_acos_pct": r["break_even_acos_pct"],
            "cash_per_unit_stocked_inr": round(r["inventory_investment"] / max(pa["inputs"]["order_quantity"], 1), 2),
            "launch_costs_inr": pa["inputs"]["launch_costs"],
            "conservative_margin_pct": next(s["result"]["margin_pct"] for s in pa["scenarios"] if s["key"] == "conservative"),
            "best_channel": pa["best_channel"],
        },
        "review_themes": themes,
        "user_status": p.status,
    }


def review_theme_facts(db: Session, product_id: int) -> dict | None:
    ds_ids = [d.id for d in db.scalars(select(ReviewDataset).where(ReviewDataset.product_id == product_id))]
    if not ds_ids:
        return None
    run = db.scalar(select(AIRun).where(AIRun.kind == "review_analysis", AIRun.status == "succeeded", AIRun.dataset_id.in_(ds_ids))
                    .order_by(AIRun.created_at.desc()).limit(1))
    if run is None:
        return None
    out = {"source": run.facts.get("source"), "analysed_at": run.created_at.date().isoformat()}
    for key, g in run.output.get("groups", {}).items():
        out[key] = [{"theme": t["title"], "reviews": t["count"], "share_pct": t["share_pct"]} for t in g.get("themes", [])[:5]]
    return out


def candidates(db: Session) -> list[Product]:
    """Shortlist for the assistant: not rejected, passes the beginner filters, best scores first, but at most
    3 per subcategory so one crowded niche cannot fill the list."""
    rows = db.scalars(select(Product).where(Product.status != "rejected", Product.passes_filters.is_(True),
                                            Product.opportunity_score.is_not(None))
                      .order_by(Product.opportunity_score.desc(), Product.score_confidence.desc()))
    per = defaultdict(int)
    out = []
    for p in rows:
        k = (p.category, p.subcategory)
        if per[k] >= MAX_PER_SUBCATEGORY:
            continue
        per[k] += 1
        out.append(p)
        if len(out) >= MAX_CANDIDATES:
            break
    return out


# ---------- recommendations ----------

class PickOut(BaseModel):
    product_id: int
    headline: str = Field(description="One line: why this product, in plain English")
    why: list[str] = Field(description="2-4 reasons, each tied to a specific fact provided")
    risks: list[str] = Field(description="1-3 main risks")
    first_steps: list[str] = Field(description="2-3 concrete next steps, e.g. request samples, verify fees, check reviews")
    suggested_first_order_units: int = Field(description="A cautious first stock order, in units")
    confidence: Literal["low", "medium", "high"]


class AvoidOut(BaseModel):
    product_id: int
    reason: str


class RecommendationOut(BaseModel):
    picks: list[PickOut] = Field(description="At most 5 products, best first. Fewer is fine if few are good.")
    portfolio_advice: str = Field(description="How to split the budget across the picks and why; 2-4 sentences")
    avoid: list[AvoidOut] = Field(description="Up to 3 candidates that may look attractive but a beginner should skip, with why")
    data_warning: str = Field(description="One or two sentences on how much to trust this advice, given the data quality")


def recommend(db: Session, user_id: str, budget: float | None = None, notes: str | None = None) -> AIRun:
    profile = latest_profile(db)
    budget = float(budget if budget is not None else (profile.budget_inr if profile else 75000))
    cands = candidates(db)
    facts = {"budget_inr": budget, "location": profile.business_location if profile else "Mumbai, Maharashtra",
             "target_margin_pct": float(profile.target_margin_pct) if profile else 20.0, "seller_notes": notes or None,
             "candidates": [product_facts(db, p) for p in cands]}
    simulated = any(p.is_simulated for p in cands)
    run = AIRun(kind="recommendation", user_id=user_id, model="", facts=facts, used_simulated_data=simulated)
    if not cands:
        run.status, run.error, run.model = "failed", "No candidates: no products pass your filters yet. Run discovery first.", "none"
        db.add(run)
        db.commit()
        return run
    import json

    prompt = (
        f"Budget: ₹{budget:,.0f} in total for the first stock, launch costs and early ads. Based in {facts['location']}. "
        f"Target contribution margin: {facts['target_margin_pct']:.0f}%.\n"
        + (f"Seller's notes: {notes}\n" if notes else "")
        + f"\nHere are {len(cands)} candidate products our system shortlisted (passing the beginner filters, best scores "
          "first, at most 3 per subcategory). Choose AT MOST 5 the seller should investigate first, so that the first "
          "orders together fit the budget. Each candidate gives cash_per_unit_stocked_inr and launch_costs_inr so you can "
          "size suggested_first_order_units. Explain each pick using the facts; never make up numbers.\n\n"
        + json.dumps(facts["candidates"], ensure_ascii=False, default=str)
    )
    try:
        res = ask_structured(SYSTEM, prompt, RecommendationOut)
    except AIError as e:
        run.status, run.error, run.model = "failed", str(e), "none"
        db.add(run)
        db.commit()
        return run
    by_id = {f["product_id"]: f for f in facts["candidates"]}
    picks, seen, total = [], set(), 0.0
    for pk in res.parsed.picks:
        if pk.product_id not in by_id or pk.product_id in seen or len(picks) >= MAX_PICKS:
            continue
        seen.add(pk.product_id)
        f = by_id[pk.product_id]
        units = max(int(pk.suggested_first_order_units), 0)
        cost = round(units * f["estimates"]["cash_per_unit_stocked_inr"] + f["estimates"]["launch_costs_inr"], 2)
        total += cost
        picks.append({**pk.model_dump(), "title": f["title"], "estimated_first_order_cost_inr": cost,
                      "margin_pct": f["estimates"]["margin_pct"], "score": f["estimates"]["opportunity_score"],
                      "competition": f["estimates"]["competition"], "simulated": f["data"].startswith("SIMULATED")})
    avoid = [{**a.model_dump(), "title": by_id[a.product_id]["title"]} for a in res.parsed.avoid if a.product_id in by_id][:3]
    run.model = res.model
    run.input_tokens, run.output_tokens = res.input_tokens, res.output_tokens
    run.output = {
        "picks": picks, "avoid": avoid, "portfolio_advice": res.parsed.portfolio_advice, "data_warning": res.parsed.data_warning,
        "budget_inr": budget, "total_first_order_cost_inr": round(total, 2), "fits_budget": total <= budget,
        "dropped_invalid_picks": len(res.parsed.picks) - len(picks) if len(res.parsed.picks) > len(picks) else 0,
    }
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


# ---------- investment report ----------

class RiskOut(BaseModel):
    risk: str
    severity: Literal["low", "medium", "high"]
    mitigation: str


class ReportOut(BaseModel):
    verdict: Literal["investigate", "request_sample", "watchlist", "reject"]
    verdict_reason: str
    summary: str = Field(description="3-5 sentence plain-English summary for a beginner")
    strengths: list[str]
    risks: list[RiskOut]
    differentiation_ideas: list[str] = Field(description="How to make a better version, tied to review themes if given")
    what_to_verify: list[str] = Field(description="Facts to check before spending money")
    supplier_questions: list[str] = Field(description="Questions to ask Indian suppliers")
    sample_plan: str = Field(description="A cautious first step: samples or a small first order, with rough size")


def investment_report(db: Session, p: Product, user_id: str) -> AIRun:
    profile = latest_profile(db)
    facts = {"budget_inr": float(profile.budget_inr) if profile else 75000.0, "product": product_facts(db, p)}
    run = AIRun(kind="investment_report", product_id=p.id, user_id=user_id, model="", facts=facts, used_simulated_data=p.is_simulated)
    import json

    prompt = (
        f"Write an investment report on this one product for a seller with a total budget of ₹{facts['budget_inr']:,.0f}. "
        "Choose a verdict from: investigate (worth deeper research), request_sample (strong enough to get supplier "
        "samples), watchlist (wait for more data or a better moment), reject (not suitable). Base everything on these "
        "facts and say where the facts are thin.\n\n" + json.dumps(facts["product"], ensure_ascii=False, default=str)
    )
    try:
        res = ask_structured(SYSTEM, prompt, ReportOut)
    except AIError as e:
        run.status, run.error, run.model = "failed", str(e), "none"
        db.add(run)
        db.commit()
        return run
    run.model, run.output = res.model, res.parsed.model_dump()
    run.input_tokens, run.output_tokens = res.input_tokens, res.output_tokens
    db.add(run)
    db.commit()
    db.refresh(run)
    return run
