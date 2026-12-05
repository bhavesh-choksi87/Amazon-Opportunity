"""Demand trend analysis from a product's stored observations.

Rules that keep this honest:
* A LOWER Best Seller Rank is better, so "improvement" means the rank number went down.
* Start and end of a window are the MEDIAN of up to three readings at each end, so one odd reading
  does not decide the trend.
* Fewer than three readings in a window means "insufficient", never a trend.
"""
from __future__ import annotations

import statistics
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

MIN_POINTS = 3
TREND_THRESHOLD = 0.10  # 10% rank movement before we call it a trend


@dataclass
class Point:
    at: datetime
    price: Decimal | None
    rank: int | None
    reviews: int | None


@dataclass
class WindowTrend:
    days: int
    observations: int
    start_rank: int | None = None
    end_rank: int | None = None
    rank_change: int | None = None  # positive = improved (rank number went down)
    rank_change_pct: float | None = None
    start_price: Decimal | None = None
    end_price: Decimal | None = None
    price_change_pct: float | None = None
    review_growth: int | None = None
    review_growth_pct: float | None = None
    median_rank: int | None = None
    direction: str = "insufficient"  # improving | stable | worsening | insufficient

    def to_dict(self) -> dict:
        d = asdict(self)
        for k in ("start_price", "end_price"):
            d[k] = str(d[k]) if d[k] is not None else None
        return d


def _median(values: list) -> float | None:
    vals = [v for v in values if v is not None]
    return statistics.median(vals) if vals else None


def window_trend(points: list[Point], days: int, now: datetime | None = None) -> WindowTrend:
    now = now or datetime.now(timezone.utc)
    window = [p for p in points if p.at >= now - timedelta(days=days)]
    t = WindowTrend(days=days, observations=len(window))
    ranked = [p for p in window if p.rank is not None]
    if ranked:
        t.median_rank = int(_median([p.rank for p in ranked]))
    if len(ranked) >= MIN_POINTS:
        head, tail = ranked[: min(3, len(ranked) // 2)], ranked[-min(3, len(ranked) // 2):]
        t.start_rank, t.end_rank = int(_median([p.rank for p in head])), int(_median([p.rank for p in tail]))
        t.rank_change = t.start_rank - t.end_rank
        t.rank_change_pct = round(t.rank_change / t.start_rank, 4) if t.start_rank else None
        if t.rank_change_pct is not None:
            t.direction = (
                "improving" if t.rank_change_pct >= TREND_THRESHOLD
                else "worsening" if t.rank_change_pct <= -TREND_THRESHOLD
                else "stable"
            )
    priced = [p for p in window if p.price is not None]
    if len(priced) >= 2:
        t.start_price, t.end_price = priced[0].price, priced[-1].price
        if t.start_price:
            t.price_change_pct = round(float((t.end_price - t.start_price) / t.start_price), 4)
    reviewed = [p for p in window if p.reviews is not None]
    if len(reviewed) >= 2:
        t.review_growth = reviewed[-1].reviews - reviewed[0].reviews
        if reviewed[0].reviews:
            t.review_growth_pct = round(t.review_growth / reviewed[0].reviews, 4)
    return t


def rank_consistency(points: list[Point], days: int = 90, now: datetime | None = None) -> float | None:
    """Coefficient of variation of rank (std / mean). Lower = steadier demand. None if too few readings."""
    now = now or datetime.now(timezone.utc)
    ranks = [p.rank for p in points if p.rank is not None and p.at >= now - timedelta(days=days)]
    if len(ranks) < 5:
        return None
    mean = statistics.mean(ranks)
    return round(statistics.pstdev(ranks) / mean, 4) if mean else None


def review_velocity(points: list[Point], days: int = 90, now: datetime | None = None) -> float | None:
    """New reviews per 30 days over the window."""
    now = now or datetime.now(timezone.utc)
    rs = [p for p in points if p.reviews is not None and p.at >= now - timedelta(days=days)]
    if len(rs) < 2:
        return None
    span_days = (rs[-1].at - rs[0].at).total_seconds() / 86400
    if span_days < 7:
        return None
    return round((rs[-1].reviews - rs[0].reviews) / span_days * 30, 1)


def seasonality(points: list[Point]) -> dict:
    """Needs a full year of rank history. Compares the best and worst monthly median rank."""
    ranked = [p for p in points if p.rank is not None]
    if not ranked or (ranked[-1].at - ranked[0].at).days < 365:
        return {"status": "unknown", "reason": "Needs at least 12 months of rank history"}
    by_month: dict[int, list[int]] = {}
    for p in ranked:
        by_month.setdefault(p.at.month, []).append(p.rank)
    medians = {m: statistics.median(v) for m, v in by_month.items() if len(v) >= 2}
    if len(medians) < 10:
        return {"status": "unknown", "reason": "Not enough readings across the year"}
    best, worst = min(medians.values()), max(medians.values())
    ratio = worst / best if best else 0
    peak = min(medians, key=medians.get)
    if ratio >= 3:
        return {"status": "seasonal", "ratio": round(ratio, 2), "peak_month": peak,
                "reason": f"Rank is about {ratio:.1f}x better in its best month than its worst"}
    return {"status": "stable", "ratio": round(ratio, 2), "reason": "Demand is fairly even across the year"}


def history_span_days(points: list[Point]) -> float:
    if len(points) < 2:
        return 0.0
    return (points[-1].at - points[0].at).total_seconds() / 86400


def points_from_snapshots(snapshots) -> list[Point]:
    pts = [Point(s.observed_at, s.price, s.sales_rank, s.review_count) for s in snapshots]
    pts.sort(key=lambda p: p.at)
    return pts


def trend_summary(points: list[Point], now: datetime | None = None) -> dict:
    return {
        "windows": {str(d): window_trend(points, d, now).to_dict() for d in (1, 7, 30, 90, 180)},
        "consistency_cv": rank_consistency(points, 90, now),
        "review_velocity_30d": review_velocity(points, 90, now),
        "seasonality": seasonality(points),
        "history_days": round(history_span_days(points), 1),
        "observations": len(points),
    }
