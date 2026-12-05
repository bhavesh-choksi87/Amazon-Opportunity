"""Opportunity scoring engine (deterministic, version-stamped).

Weights from the brief (100 points):
  Sales demand 25 · Demand growth and consistency 15 · Competition opportunity 15 ·
  Profit margin potential 20 · Customer review opportunity 10 · Supplier availability 5 ·
  Shipping and return risk 5 · Seasonality and demand stability 5

The score and the confidence are separate numbers. Missing or unreliable data never earns points,
and lowers confidence.
  * Profit margin potential comes from the profit calculator (Phase 4). With the user's saved costs it can
    earn the full 20; with assumed costs (purchase at 30% of price) it is provisional and capped at 14.
  * Supplier availability (Phase 6) comes from the supplier database: a verified supplier's quote for the product
    earns 5/5. Without supplier evidence it is provisional, based on product type only, and capped at 3/5.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    CompetitorAnalysis,
    InvestmentProfile,
    Product,
    ProductScore,
    SearchTrendPoint,
)
from app.services.competition import Analysis, analyse_all
from app.services.fees import default_schedule
from app.services.profit import quick_margin
from app.services.profit_store import latest_calcs, load_schedule
from app.services.trends import (
    Point,
    points_from_snapshots,
    rank_consistency,
    seasonality,
    window_trend,
)

VERSION = "v3"  # v2: margin from the profit calculator (Phase 4); v3: supplier availability from suppliers (Phase 6)

CLASSES = [(80, "EXCELLENT OPPORTUNITY"), (70, "STRONG OPPORTUNITY"), (55, "MODERATE OPPORTUNITY"), (40, "WEAK OPPORTUNITY"), (0, "AVOID FOR NOW")]

RANK_FULL, RANK_ZERO = 500, 200_000      # rank at/below 500 = full demand points; 200k+ = none
UNITS_ZERO, UNITS_FULL = 30, 1000        # monthly units (lower bound) scale


@dataclass
class Component:
    key: str
    label: str
    points: float
    max_points: int
    explanation: str
    provisional: bool = False
    missing: bool = False


@dataclass
class ScoreResult:
    total: int
    confidence: int
    completeness: int
    classification: str
    components: list[Component]
    risk_flags: list[str]
    confidence_notes: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def classify(total: int) -> str:
    return next(name for limit, name in CLASSES if total >= limit)


def _log_scale(value: float, best: float, worst: float, invert: bool) -> float:
    """0..1 on a log scale. invert=True when lower values are better (ranks)."""
    v = max(min(value, max(best, worst)), min(best, worst))
    a, b, x = math.log10(best), math.log10(worst), math.log10(v)
    frac = (x - b) / (a - b)
    return max(0.0, min(1.0, frac)) if invert else max(0.0, min(1.0, frac))


def margin_points(margin_pct: float) -> int:
    """Contribution margin (% of price excluding GST) to points out of 20. The brief's minimum is 20%."""
    for limit, pts in ((35, 20), (30, 18), (25, 16), (20, 13), (15, 9), (10, 5), (0.01, 2)):
        if margin_pct >= limit:
            return pts
    return 0


def search_interest_change(points: list[tuple[datetime, int]]) -> float | None:
    """Average of the latest 12 periods vs the 12 before. None if there are fewer than 24 periods."""
    if len(points) < 24:
        return None
    vals = [v for _, v in sorted(points)]
    recent, before = vals[-12:], vals[-24:-12]
    b = sum(before) / 12
    if b == 0:
        return None
    return round((sum(recent) / 12 - b) / b, 3)


def score_product(
    p: Product,
    pts: list[Point],
    comp: Analysis | None,
    profile_min: Decimal,
    profile_max: Decimal,
    trend_points: list[tuple[datetime, int]] | None = None,
    now: datetime | None = None,
    schedule: dict | None = None,
    saved_calc: dict | None = None,
    supplier: dict | None = None,
    target_margin: float = 20.0,
) -> ScoreResult:
    now = now or datetime.now(timezone.utc)
    comps: list[Component] = []
    flags = set(p.risk_flags or [])

    # 1. Sales demand (25)
    w30 = window_trend(pts, 30, now)
    rank = w30.median_rank or p.sales_rank
    rank_part = _log_scale(rank, RANK_FULL, RANK_ZERO, invert=True) if rank else None
    units_part = (
        _log_scale(p.estimated_monthly_demand, UNITS_FULL, UNITS_ZERO, invert=False) if p.estimated_monthly_demand else None
    )
    if rank_part is None and units_part is None:
        comps.append(Component("demand", "Sales demand", 0, 25, "No sales rank or unit data, so no demand points.", missing=True))
    else:
        best = max(x for x in (rank_part, units_part) if x is not None)
        parts = []
        if rank is not None:
            parts.append(f"{'30-day median' if w30.median_rank else 'current'} best seller rank #{rank:,}")
        if p.estimated_monthly_demand:
            parts.append(f"{p.estimated_monthly_demand:,}+ bought per month ({p.demand_source})")
        comps.append(Component("demand", "Sales demand", round(25 * best, 1), 25,
                               f"Based on {' and '.join(parts)}. Rank #500 or better earns full points; #200,000 earns none. "
                               "Ranks are within the product's main category."))

    # 2. Demand growth and consistency (15)
    w90 = window_trend(pts, 90, now)
    trend = w90 if w90.direction != "insufficient" else w30
    cv = rank_consistency(pts, 90, now)
    si = search_interest_change(trend_points or [])
    trend_max, cons_max = (6, 5) if si is not None else (8, 7)
    trend_pts = {"improving": 1.0, "stable": 0.6, "worsening": 0.15}.get(trend.direction, 0) * trend_max
    cons_pts = 0 if cv is None else (cons_max if cv < 0.25 else cons_max * 0.6 if cv < 0.5 else cons_max * 0.2 if cv < 0.8 else 0)
    expl = []
    if trend.direction == "insufficient":
        expl.append("Not enough readings to judge the trend (needs 3+)")
    else:
        expl.append(f"Rank {trend.direction} over {trend.days} days ({(trend.rank_change_pct or 0) * 100:+.0f}%)")
    expl.append("rank too few readings for a consistency check" if cv is None else f"rank variation {cv:.0%} ({'steady' if cv < 0.25 else 'moderate' if cv < 0.5 else 'jumpy'})")
    si_pts = 0.0
    if si is not None:
        si_pts = 4 if si >= 0.1 else 2 if si > -0.1 else 0
        expl.append(f"search interest {si:+.0%} vs the previous 12 periods")
    else:
        expl.append("no search-interest data imported, so its weight moved to rank trend and consistency")
    comps.append(Component("growth", "Demand growth and consistency", round(trend_pts + cons_pts + si_pts, 1), 15,
                           "; ".join(expl).capitalize() + ".", missing=trend.direction == "insufficient" and cv is None))

    # 3. Competition opportunity (15)
    if comp is None:
        comps.append(Component("competition", "Competition opportunity", 0, 15, "No competitor data.", missing=True))
    else:
        pts_map = {"LOW": 15, "MODERATE": 10, "HIGH": 5, "VERY HIGH": 0}
        comps.append(Component("competition", "Competition opportunity", pts_map[comp.difficulty], 15,
                               f"Competition is {comp.difficulty} against {comp.metrics['competitor_count']} tracked competitors "
                               f"in {comp.group_label}.", provisional=comp.provisional))

    # 4. Profit margin potential (20): from the profit calculator
    price = p.current_price
    schedule = schedule or default_schedule()
    fees_verified = schedule.get("status") == "verified"
    margin_pct: float | None = None
    if price is None:
        comps.append(Component("margin", "Profit margin potential", 0, 20, "No selling price observed.", missing=True))
    else:
        in_range = profile_min <= price <= profile_max
        if saved_calc is not None:
            margin_pct = float(saved_calc["margin_pct"])
            m = margin_points(margin_pct)
            why = (f"{margin_pct:.1f}% contribution margin from your saved profit calculation "
                   f"({saved_calc['channel_label']}, your costs)")
            cap, provisional = 20, not fees_verified
        else:
            q = quick_margin(float(price), p.category, p.weight_grams, schedule, target=target_margin)
            margin_pct = q.margin_pct
            m = margin_points(margin_pct)
            why = (f"about {margin_pct:.1f}% contribution margin, ASSUMING a purchase cost of ₹{q.purchase_cost:,.0f} "
                   "(30% of price), Easy Ship and typical packaging and ad costs. Enter your real costs in the profit "
                   "calculator to replace this assumption")
            cap, provisional = 14, True
        if not in_range:
            cap = min(cap, 6)
            why += f"; ₹{price:,.0f} is outside your ₹{profile_min:,.0f}–₹{profile_max:,.0f} price range"
        if not fees_verified:
            why += "; Amazon fees are estimates until you verify them"
        pts_ = min(m, cap)
        if pts_ < m:
            why += f" (capped at {cap} of 20)"
        comps.append(Component("margin", "Profit margin potential", pts_, 20, why[0].upper() + why[1:] + ".", provisional=provisional))

    # 5. Customer review opportunity (10)
    if comp is None or comp.metrics.get("competitor_count", 0) == 0:
        comps.append(Component("reviews", "Customer review opportunity", 0, 10, "No competitor ratings to compare.", missing=True))
    else:
        r, why = 0, []
        poor = comp.metrics.get("poor_rating_count", 0)
        if poor >= 2:
            r += 4; why.append(f"{poor} competitors rated under 3.8 stars")
        elif poor == 1:
            r += 2; why.append("1 competitor rated under 3.8 stars")
        avg = comp.metrics.get("avg_rating")
        if avg is not None and avg < 4.0:
            r += 3; why.append(f"competitors average {avg} stars")
        elif avg is not None and avg < 4.2:
            r += 1; why.append(f"competitors average {avg} stars")
        if p.rating is not None and p.rating < 4 and p.sales_rank and p.sales_rank < 20000:
            r += 3; why.append(f"this product sells well despite {p.rating} stars, so buyers want a better version")
        comps.append(Component("reviews", "Customer review opportunity", min(r, 10), 10,
                               ("; ".join(why).capitalize() if why else "Competitors are generally well rated") +
                               ". Based on star ratings only. Complaint themes from review text are in Review Intelligence and are kept out of the score because they are AI-grouped."))

    # 6. Supplier availability (5): from the supplier database (Phase 6)
    hard = flags & {"electronic", "restricted", "counterfeit_prone"}
    sup = supplier or {}
    sup_verified = bool(sup.get("verified_quote") or sup.get("verified_in_category"))
    if sup.get("verified_quote"):
        names = ", ".join(sorted(set(sup.get("verified_names") or []))[:3])
        comps.append(Component("supplier", "Supplier availability", 5, 5, f"A verified supplier has quoted for this product ({names})."))
    elif sup.get("verified_in_category"):
        comps.append(Component("supplier", "Supplier availability", 4, 5,
                               "A verified supplier in your database covers this category, but has not quoted for this product yet."))
    elif sup.get("lead_quote") or sup.get("lead_in_category"):
        what = "a quote from a supplier you have not verified yet" if sup.get("lead_quote") else "unverified supplier leads in this category"
        comps.append(Component("supplier", "Supplier availability", 3, 5,
                               f"PROVISIONAL: {what}. Finish the verification checklist to earn the full 5.", provisional=True))
    else:
        comps.append(Component("supplier", "Supplier availability", 1 if hard else 3, 5,
                               ("PROVISIONAL: " + (f"harder to source ({', '.join(sorted(hard))})" if hard else "a simple, non-electronic product, likely easy to source in India")
                                + ". No suppliers saved for it yet; capped at 3 of 5 until a supplier is verified."), provisional=True))

    # 7. Shipping and return risk (5)
    s, why = 5, []
    for f, n, label in (("fragile", 3, "fragile"), ("electronic", 2, "electronic"), ("heavy", 2, "heavy"), ("oversize", 1, "large package"), ("low_rating", 1, "low rating suggests returns")):
        if f in flags:
            s -= n; why.append(label)
    if p.weight_grams is None:
        s -= 1; why.append("weight unknown")
    comps.append(Component("shipping", "Shipping and return risk", max(s, 0), 5,
                           ("Risks: " + ", ".join(why) if why else "Light, non-fragile and well rated: low shipping and return risk") + ".",
                           missing=p.weight_grams is None))

    # 8. Seasonality and demand stability (5)
    season = seasonality(pts)
    if season["status"] == "seasonal" or "seasonal" in flags:
        comps.append(Component("seasonality", "Seasonality and demand stability", 1, 5,
                               "Seasonal demand: " + (season.get("reason") if season["status"] == "seasonal" else "the product looks seasonal from its name") + "."))
    elif season["status"] == "stable":
        comps.append(Component("seasonality", "Seasonality and demand stability", 5, 5, "A full year of history shows steady demand."))
    else:
        v = 2 if cv is None else 3 if cv < 0.35 else 2
        comps.append(Component("seasonality", "Seasonality and demand stability", v, 5,
                               f"PROVISIONAL: less than 12 months of history, so seasonality is unknown; {'steady' if v == 3 else 'not yet steady'} recent rank.",
                               provisional=True))

    total = int(round(sum(c.points for c in comps)))

    # Data completeness: 10 facts that matter
    facts = {
        "price": p.current_price is not None, "sales rank": p.sales_rank is not None,
        "review count": p.review_count is not None, "rating": p.rating is not None,
        "seller count": p.offer_count is not None, "weight": p.weight_grams is not None,
        "package size": p.length_cm is not None, "monthly units": p.estimated_monthly_demand is not None,
        "5+ readings": len(pts) >= 5, "3+ competitors": comp is not None and comp.metrics["competitor_count"] >= 3,
    }
    completeness = round(100 * sum(facts.values()) / len(facts))
    missing = [k for k, ok in facts.items() if not ok]

    # Confidence: separate from the score
    conf, notes = 100, []

    def less(n: int, why: str):
        nonlocal conf
        conf -= n
        notes.append(f"-{n}: {why}")

    for k, n in (("price", 15), ("sales rank", 15), ("review count", 10)):
        if not facts[k]:
            less(n, f"no {k}")
    span = (pts[-1].at - pts[0].at).days if len(pts) >= 2 else 0
    if len(pts) < 5:
        less(25, "fewer than 5 readings")
    elif span < 30:
        less(15, "less than 30 days of history")
    if comp is None or comp.provisional:
        less(10, "fewer than 3 competitors tracked")
    if p.data_source == "csv_import":
        less(10, "imported file, not a live source")
    if not sup_verified:
        less(5, "no verified supplier yet")
    if price is not None and saved_calc is None:
        less(10, "profit uses an assumed purchase cost; enter your costs in the profit calculator")
    if not fees_verified:
        less(5, "Amazon fees are estimates until you verify them")
    if p.is_simulated:
        conf = min(conf, 20)
        notes.append("capped at 20: simulated demo data")
    conf = max(0, min(100, conf))

    # Plain-language risk flags (brief, Module 6)
    risks = []
    if len(pts) < 5 or span < 30:
        risks.append("Insufficient sales history")
    if comp and comp.difficulty in ("HIGH", "VERY HIGH"):
        risks.append("Highly competitive market")
    if "heavy" in flags or "oversize" in flags:
        risks.append("Excessive weight or size")
    if flags & {"fragile", "electronic", "low_rating"}:
        risks.append("High return risk")
    if "seasonal" in flags or season["status"] == "seasonal":
        risks.append("Seasonal demand")
    if "restricted" in flags:
        risks.append("Restricted product category")
    if "counterfeit_prone" in flags:
        risks.append("Counterfeit-prone or brand-sensitive")
    if not sup_verified:
        risks.append("Unverified supplier")
    if not fees_verified:
        risks.append("Incomplete Amazon fee data")
    if margin_pct is not None and margin_pct < target_margin:
        risks.append("Low profit margin")

    return ScoreResult(total, conf, completeness, classify(total), comps, risks, notes, missing)


def recalculate_all(db: Session, now: datetime | None = None) -> int:
    """Re-run competitor analysis and scoring for every product. Returns the number scored."""
    now = now or datetime.now(timezone.utc)
    products = list(db.scalars(select(Product)))
    if not products:
        return 0
    profile = db.scalar(select(InvestmentProfile).order_by(InvestmentProfile.updated_at.desc()).limit(1))
    pmin = profile.min_price_inr if profile else Decimal("299")
    pmax = profile.max_price_inr if profile else Decimal("999")
    target = float(profile.target_margin_pct) if profile else 20.0
    schedule = load_schedule(db)
    calcs = latest_calcs(db)
    from app.services.suppliers import availability

    supply = availability(db)

    trend_rows = db.execute(select(SearchTrendPoint.keyword, SearchTrendPoint.period_start, SearchTrendPoint.value)).all()
    trends: dict[str, list[tuple[datetime, int]]] = {}
    for kw, at, v in trend_rows:
        trends.setdefault(kw.lower(), []).append((at, v))

    analyses = analyse_all(products, now)
    existing_ca = {c.product_id: c for c in db.scalars(select(CompetitorAnalysis))}
    latest_scores = {}
    for s in db.scalars(select(ProductScore).order_by(ProductScore.product_id, ProductScore.calculated_at)):
        latest_scores[s.product_id] = s

    for p in products:
        a = analyses.get(p.id)
        ca = existing_ca.get(p.id) or CompetitorAnalysis(product_id=p.id)
        if a:
            ca.calculated_at, ca.group_label, ca.competitor_ids = now, a.group_label, a.competitor_ids
            ca.metrics, ca.difficulty, ca.difficulty_points = a.metrics, a.difficulty, a.difficulty_points
            ca.reasons, ca.opportunities, ca.provisional = a.reasons, a.opportunities, a.provisional
            db.add(ca)
        pts = points_from_snapshots(p.snapshots)
        r = score_product(p, pts, a, pmin, pmax, trends.get((p.trend_keyword or "").lower()), now,
                          schedule=schedule, saved_calc=calcs.get(p.id), target_margin=target,
                          supplier=supply.get(p.id))
        comps = [asdict(c) for c in r.components]
        prev = latest_scores.get(p.id)
        if prev and prev.version == VERSION and prev.total == r.total and prev.confidence == r.confidence and prev.components == comps:
            prev.calculated_at = now  # unchanged: just mark it as re-checked
        else:
            db.add(ProductScore(product_id=p.id, calculated_at=now, version=VERSION, total=r.total, confidence=r.confidence,
                                completeness=r.completeness, classification=r.classification, components=comps,
                                risk_flags=r.risk_flags, confidence_notes=r.confidence_notes, missing=r.missing))
        p.opportunity_score, p.score_confidence, p.score_class = r.total, r.confidence, r.classification
        p.competition_level = a.difficulty if a else None
    db.commit()
    return len(products)
