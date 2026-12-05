"""Hot Products lists (brief, Module 2). Every list needs 3+ readings in the chosen period,
so a single observation is never presented as growth. A lower rank number is better."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.models import Product
from app.services.trends import WindowTrend, points_from_snapshots, rank_consistency, window_trend

LISTS = {
    "trending": ("Top trending", "Biggest best seller rank improvement in the period."),
    "bestselling": ("Bestselling", "Best (lowest) median best seller rank in the period."),
    "fast_growing": ("Fast-growing", "Fastest growth in customer reviews, a sign of rising sales."),
    "emerging": ("Emerging", "Listed on Amazon in the last 6 months and already ranking under #20,000."),
    "high_demand": ("High demand", "Consistently strong: median rank under #5,000 with steady readings."),
    "seasonal": ("Seasonal", "Products flagged as seasonal. Time launches and stock carefully."),
    "falling_prices": ("Falling prices", "Price dropped 5% or more in the period. Can signal a price war."),
    "weakening": ("Weakening demand", "Rank got 15% or more worse in the period."),
}


@dataclass
class HotItem:
    product: Product
    trend: WindowTrend


def hot_lists(products: list[Product], days: int, limit: int = 10, now: datetime | None = None) -> dict[str, list[HotItem]]:
    now = now or datetime.now(timezone.utc)
    rows = []
    for p in products:
        pts = points_from_snapshots(p.snapshots)
        rows.append((p, window_trend(pts, days, now), rank_consistency(pts, max(days, 30), now)))
    valid = [(p, t, cv) for p, t, cv in rows if t.direction != "insufficient"]

    def take(items):
        return [HotItem(p, t) for p, t, _ in items[:limit]]

    out = {
        "trending": take(sorted((r for r in valid if r[1].direction == "improving"), key=lambda r: -(r[1].rank_change_pct or 0))),
        "bestselling": take(sorted(valid, key=lambda r: r[1].median_rank or 10**9)),
        "fast_growing": take(sorted((r for r in valid if (r[1].review_growth_pct or 0) > 0), key=lambda r: -(r[1].review_growth_pct or 0))),
        "emerging": take(sorted((r for r in valid if r[0].listed_since and r[0].listed_since >= now - timedelta(days=180)
                                 and (r[1].median_rank or 10**9) < 20000), key=lambda r: r[1].median_rank or 10**9)),
        "high_demand": take(sorted((r for r in valid if (r[1].median_rank or 10**9) < 5000 and r[2] is not None and r[2] < 0.35),
                                   key=lambda r: r[1].median_rank or 10**9)),
        "seasonal": take(sorted((r for r in rows if "seasonal" in (r[0].risk_flags or [])), key=lambda r: r[1].median_rank or 10**9)),
        "falling_prices": take(sorted((r for r in valid if (r[1].price_change_pct or 0) <= -0.05), key=lambda r: r[1].price_change_pct or 0)),
        "weakening": take(sorted((r for r in valid if (r[1].rank_change_pct or 0) <= -0.15), key=lambda r: r[1].rank_change_pct or 0)),
    }
    return out
