"""Competitor analysis.

Competitors of a product are the other tracked products in the same (most specific) category, with
the same kind of data (live vs simulated never mix). Pull more of them with "Fetch competitors".

The difficulty rating is a points system so every point has a stated reason. A low review count on
its own is never treated as low competition: many sellers or strong sales ranks still add points.
"""
from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.models import Product

ESTABLISHED_MIN_REVIEWS = 500
ESTABLISHED_MIN_RATING = Decimal("4.0")
POOR_RATING = Decimal("3.8")
NEW_ENTRANT_DAYS = 180
MIN_GROUP_FOR_CONFIDENCE = 3

LEVELS = [(1, "LOW"), (3, "MODERATE"), (5, "HIGH")]  # points <= threshold -> level; above -> VERY HIGH


@dataclass
class Analysis:
    group_label: str
    competitor_ids: list[int]
    metrics: dict
    difficulty: str
    difficulty_points: int
    reasons: list[str] = field(default_factory=list)
    opportunities: list[str] = field(default_factory=list)
    provisional: bool = False


def group_key(p: Product) -> tuple:
    if p.category_external_id:
        return ("cat", p.category_external_id, p.is_simulated)
    return ("sub", p.category or "", p.subcategory or "", p.is_simulated)


def group_label(p: Product) -> str:
    return " › ".join(x for x in (p.category, p.subcategory) if x) or "Uncategorised"


def level_for(points: int) -> str:
    for limit, name in LEVELS:
        if points <= limit:
            return name
    return "VERY HIGH"


def _price_buckets(prices: list[float]) -> list[dict]:
    if not prices:
        return []
    lo, hi = min(prices), max(prices)
    width = 100 if hi - lo <= 1000 else 250
    start = int(lo // width * width)
    buckets: dict[int, int] = defaultdict(int)
    for p in prices:
        buckets[int((p - start) // width)] += 1
    out = []
    for i in range(0, max(buckets) + 1):
        a = start + i * width
        out.append({"from": a, "to": a + width, "count": buckets.get(i, 0)})
    return out


def analyse(product: Product, competitors: list[Product], now: datetime | None = None, label: str | None = None) -> Analysis:
    now = now or datetime.now(timezone.utc)
    market = [product, *competitors]  # the product competes in this market too
    prices = [float(p.current_price) for p in competitors if p.current_price is not None]
    ratings = [float(p.rating) for p in competitors if p.rating is not None]
    reviews = [p.review_count for p in competitors if p.review_count is not None]
    offers = [p.offer_count for p in competitors if p.offer_count is not None]
    ranks = [p.sales_rank for p in competitors if p.sales_rank is not None]

    established = [
        p for p in competitors
        if (p.review_count or 0) >= ESTABLISHED_MIN_REVIEWS and (p.rating or 0) >= ESTABLISHED_MIN_RATING
    ]
    market_reviews = sorted((p.review_count or 0 for p in market), reverse=True)
    total_reviews = sum(market_reviews)
    top3_share = round(sum(market_reviews[:3]) / total_reviews, 3) if total_reviews else None

    brands = Counter(p.brand.strip().lower() for p in market if p.brand)
    display = {p.brand.strip().lower(): p.brand.strip() for p in market if p.brand}
    top_brand, top_brand_n = (brands.most_common(1)[0] if brands else (None, 0))
    top_brand = display.get(top_brand, top_brand)
    branded = sum(brands.values())
    top_brand_share = round(top_brand_n / branded, 3) if branded >= 3 else None

    listed = [p for p in competitors if p.listed_since is not None]
    new_entrants = [p for p in listed if p.listed_since >= now - timedelta(days=NEW_ENTRANT_DAYS)]

    metrics = {
        "competitor_count": len(competitors),
        "established_count": len(established),
        "avg_price": round(statistics.mean(prices), 2) if prices else None,
        "median_price": round(statistics.median(prices), 2) if prices else None,
        "min_price": min(prices) if prices else None,
        "max_price": max(prices) if prices else None,
        "avg_rating": round(statistics.mean(ratings), 2) if ratings else None,
        "avg_reviews": round(statistics.mean(reviews)) if reviews else None,
        "median_reviews": round(statistics.median(reviews)) if reviews else None,
        "avg_offers": round(statistics.mean(offers), 1) if offers else None,
        "best_competitor_rank": min(ranks) if ranks else None,
        "top3_review_share": top3_share,
        "top_brand": top_brand,
        "top_brand_share": top_brand_share,
        "brands_known": branded,
        "new_entrants_180d": len(new_entrants),
        "listing_dates_known": len(listed),
        "poor_rating_count": sum(1 for p in competitors if p.rating is not None and p.rating < POOR_RATING),
        "price_distribution": _price_buckets(prices),
    }

    points, reasons = 0, []

    def add(n: int, why: str):
        nonlocal points
        points += n
        reasons.append(f"+{n}: {why}" if n else why)

    n_est = len(established)
    if n_est >= 6:
        add(3, f"{n_est} established competitors (500+ reviews and 4+ stars)")
    elif n_est >= 3:
        add(2, f"{n_est} established competitors (500+ reviews and 4+ stars)")
    elif n_est >= 1:
        add(1, f"{n_est} established competitor{'s' if n_est > 1 else ''} (500+ reviews and 4+ stars)")
    else:
        add(0, "No established competitors with 500+ reviews and 4+ stars")

    avg_rev = metrics["avg_reviews"] or 0
    if avg_rev >= 3000:
        add(2, f"Competitors average {avg_rev:,} reviews: hard to match for a new listing")
    elif avg_rev >= 1000:
        add(1, f"Competitors average {avg_rev:,} reviews")

    if top3_share is not None and top3_share >= 0.7 and len(market) >= 4:
        add(1, f"The top 3 listings hold {round(top3_share * 100)}% of all reviews: buyers concentrate on a few leaders")

    if metrics["avg_offers"] is not None and metrics["avg_offers"] >= 15:
        add(1, f"About {metrics['avg_offers']:.0f} sellers per listing: heavy price competition")
    if product.offer_count is not None and product.offer_count >= 20:
        add(1, f"This listing alone has {product.offer_count} sellers")

    if top_brand_share is not None and top_brand_share >= 0.5:
        add(1, f"One brand ({top_brand}) has {round(top_brand_share * 100)}% of listings")

    # Low reviews do not automatically mean low competition
    if avg_rev < 1000 and (len(competitors) >= 10 or (metrics["best_competitor_rank"] or 10**9) < 1000):
        add(1, "Review counts are low, but there are many sellers or very strong sales ranks, so competition is still real")

    provisional = len(competitors) < MIN_GROUP_FOR_CONFIDENCE
    if provisional:
        reasons.append(
            f"Only {len(competitors)} competitor{'s' if len(competitors) != 1 else ''} tracked in this category: "
            "rating is provisional. Use 'Fetch competitors' to pull more."
        )

    opportunities = []
    if metrics["poor_rating_count"] >= 2:
        opportunities.append(f"{metrics['poor_rating_count']} competitors are rated below {POOR_RATING} stars: room for a better-made product")
    med = metrics["median_price"]
    if med:
        pricey_basic = [p for p in competitors if p.current_price and float(p.current_price) > med * 1.3 and (p.rating or 5) < 4]
        if pricey_basic:
            opportunities.append(f"{len(pricey_basic)} competitor{'s charge' if len(pricey_basic) > 1 else ' charges'} 30%+ above the median price with under 4 stars")
    if product.sales_rank and product.sales_rank < 5000 and (product.offer_count or 0) <= 3:
        opportunities.append("Strong sales rank with only a few sellers: demand looks high relative to supply")
    if metrics["new_entrants_180d"] and n_est <= 2:
        opportunities.append(f"{metrics['new_entrants_180d']} listing{'s' if metrics['new_entrants_180d'] > 1 else ''} launched in the last 6 months are already competing: new sellers can get in")
    elif metrics["new_entrants_180d"] == 0 and metrics["listing_dates_known"] >= 3:
        reasons.append("No new listings in the last 6 months among tracked competitors")

    return Analysis(
        group_label=label or group_label(product),
        competitor_ids=[p.id for p in competitors],
        metrics=metrics,
        difficulty=level_for(points),
        difficulty_points=points,
        reasons=reasons,
        opportunities=opportunities,
        provisional=provisional,
    )


def analyse_all(products: list[Product], now: datetime | None = None) -> dict[int, Analysis]:
    """Compare each product with its own (sub)category; if fewer than 3 competitors are tracked
    there, widen to the main category so the rating rests on more listings."""
    narrow: dict[tuple, list[Product]] = defaultdict(list)
    wide: dict[tuple, list[Product]] = defaultdict(list)
    for p in products:
        narrow[group_key(p)].append(p)
        wide[(p.category or "", p.is_simulated)].append(p)
    out = {}
    for p in products:
        peers = [c for c in narrow[group_key(p)] if c.id != p.id]
        label = group_label(p)
        if len(peers) < MIN_GROUP_FOR_CONFIDENCE:
            wider = [c for c in wide[(p.category or "", p.is_simulated)] if c.id != p.id]
            if len(wider) > len(peers):
                peers, label = wider, f"{p.category or 'Uncategorised'} (whole category: too few tracked in {p.subcategory or 'this subcategory'})"
        out[p.id] = analyse(p, peers, now, label)
    return out
