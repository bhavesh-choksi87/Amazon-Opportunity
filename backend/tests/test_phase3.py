from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.integrations.base import ProviderError
from app.services.competition import analyse, analyse_all, level_for
from app.services.scoring import classify, score_product, search_interest_change
from app.services.search_trends import parse_trends_csv
from app.services.trends import Point, rank_consistency, seasonality, window_trend

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def series(ranks, days_apart=3, price=Decimal("499"), reviews_start=100, step=5):
    n = len(ranks)
    return [Point(NOW - timedelta(days=(n - 1 - i) * days_apart), price, r, reviews_start + i * step) for i, r in enumerate(ranks)]


def prod(**kw):
    base = dict(id=1, category="Home & Kitchen", subcategory="Storage", category_external_id="c1", is_simulated=False,
                current_price=Decimal("599"), sales_rank=3000, review_count=200, rating=Decimal("4.2"), offer_count=3,
                brand="A", listed_since=None, weight_grams=400, length_cm=Decimal(20), estimated_monthly_demand=None,
                demand_source=None, risk_flags=[], data_source="keepa", snapshots=[])
    base.update(kw)
    return SimpleNamespace(**base)


# ---------- trends ----------

def test_rank_improvement_direction():
    t = window_trend(series([10000, 9000, 8000, 6000, 5000, 4000]), 30, NOW)
    assert t.direction == "improving" and t.rank_change > 0  # lower rank = better
    t = window_trend(series([4000, 5000, 6000, 8000, 9000, 10000]), 30, NOW)
    assert t.direction == "worsening" and t.rank_change < 0


def test_single_observation_is_not_a_trend():
    t = window_trend(series([5000]), 30, NOW)
    assert t.direction == "insufficient" and t.rank_change is None
    assert window_trend(series([5000, 2000]), 30, NOW).direction == "insufficient"


def test_one_spike_does_not_flip_trend():
    # median of the end readings ignores one odd spike
    t = window_trend(series([5000, 5000, 5000, 5000, 900, 5000, 5000]), 30, NOW)
    assert t.direction == "stable"


def test_window_limits_points():
    pts = series([9000] * 20 + [3000] * 3, days_apart=10)
    assert window_trend(pts, 30, NOW).observations == 4  # readings 0, 10, 20 and 30 days ago


def test_consistency_and_seasonality():
    assert rank_consistency(series([5000] * 10), 90, NOW) == 0
    assert rank_consistency(series([5000, 5000]), 90, NOW) is None
    assert seasonality(series([5000] * 20))["status"] == "unknown"
    year = []
    for d in range(0, 380, 5):
        at = NOW - timedelta(days=d)
        year.append(Point(at, None, 500 if at.month in (10, 11) else 5000, None))
    year.sort(key=lambda p: p.at)
    s = seasonality(year)
    assert s["status"] == "seasonal" and s["peak_month"] in (10, 11)


# ---------- competition ----------

def test_competition_levels():
    assert [level_for(n) for n in (0, 1, 2, 3, 4, 5, 6)] == ["LOW", "LOW", "MODERATE", "MODERATE", "HIGH", "HIGH", "VERY HIGH"]


def test_entrenched_market_is_hard():
    me = prod(id=1)
    comps = [prod(id=i, review_count=8000, rating=Decimal("4.5"), brand="Big", offer_count=20) for i in range(2, 10)]
    a = analyse(me, comps, NOW)
    assert a.difficulty == "VERY HIGH" and a.metrics["established_count"] == 8
    assert any("established" in r for r in a.reasons)


def test_low_reviews_do_not_mean_low_competition():
    me = prod(id=1)
    comps = [prod(id=i, review_count=50, rating=Decimal("4.1"), brand=f"B{i}", sales_rank=400 + i) for i in range(2, 14)]
    a = analyse(me, comps, NOW)
    assert any("still real" in r for r in a.reasons) and a.difficulty_points >= 1


def test_opportunities_and_metrics():
    me = prod(id=1, sales_rank=2000, offer_count=2)
    comps = [prod(id=2, rating=Decimal("3.2"), current_price=Decimal("900")), prod(id=3, rating=Decimal("3.5")),
             prod(id=4, current_price=Decimal("499"), listed_since=NOW - timedelta(days=30))]
    a = analyse(me, comps, NOW)
    assert a.metrics["median_price"] == 599 and a.metrics["poor_rating_count"] == 2 and a.metrics["new_entrants_180d"] == 1
    joined = " ".join(a.opportunities)
    assert "below 3.8" in joined and "few sellers" in joined and "30%+" in joined
    assert sum(b["count"] for b in a.metrics["price_distribution"]) == 3


def test_small_group_is_provisional_and_widens():
    a = analyse(prod(id=1), [prod(id=2)], NOW)
    assert a.provisional
    ps = [prod(id=1, category_external_id="x"), *[prod(id=i, category_external_id=f"y{i}") for i in range(2, 6)]]
    out = analyse_all(ps, NOW)
    assert len(out[1].competitor_ids) == 4 and "whole category" in out[1].group_label
    sim = prod(id=9, is_simulated=True)
    assert 9 not in analyse_all([*ps, sim], NOW)[1].competitor_ids  # live and simulated never mix


# ---------- scoring ----------

def comp_for(level="LOW", count=5, provisional=False, **metrics):
    from app.services.competition import Analysis
    m = {"competitor_count": count, "poor_rating_count": 0, "avg_rating": 4.3}
    m.update(metrics)
    return Analysis("Home & Kitchen", list(range(count)), m, level, 0, [], [], provisional)


def total_of(r, key):
    return next(c for c in r.components if c.key == key)


def test_weights_sum_to_100():
    r = score_product(prod(), series([3000] * 40), comp_for(), Decimal(299), Decimal(999), now=NOW)
    assert sum(c.max_points for c in r.components) == 100


def test_demand_extremes():
    best = score_product(prod(sales_rank=1), series([1] * 10), comp_for(), Decimal(299), Decimal(999), now=NOW)
    worst = score_product(prod(sales_rank=10_000_000), series([10_000_000] * 10), comp_for(), Decimal(299), Decimal(999), now=NOW)
    assert total_of(best, "demand").points == 25 and total_of(worst, "demand").points == 0


def test_missing_data_earns_nothing_and_lowers_confidence():
    p = prod(current_price=None, sales_rank=None, review_count=None, rating=None, offer_count=None, weight_grams=None, length_cm=None)
    r = score_product(p, [], None, Decimal(299), Decimal(999), now=NOW)
    assert total_of(r, "demand").points == 0 and total_of(r, "demand").missing
    assert total_of(r, "margin").points == 0 and total_of(r, "competition").points == 0
    assert r.confidence <= 20 and r.completeness <= 10
    assert "Insufficient sales history" in r.risk_flags
    full = score_product(prod(), series([3000] * 40, days_apart=2), comp_for(), Decimal(299), Decimal(999), now=NOW)
    assert full.confidence > r.confidence and full.total > r.total


def test_score_and_confidence_are_separate_and_capped_for_simulated():
    r = score_product(prod(is_simulated=True, sales_rank=300), series([300] * 40, days_apart=2), comp_for(), Decimal(299), Decimal(999), now=NOW)
    assert r.total >= 60 and r.confidence == 20


def test_provisional_caps():
    r = score_product(prod(current_price=Decimal("899")), series([3000] * 10), comp_for(), Decimal(299), Decimal(999), now=NOW)
    m = total_of(r, "margin")
    assert m.provisional and 0 < m.points <= 14 and "ASSUMING" in m.explanation  # assumed costs: capped at 14
    assert total_of(r, "supplier").points == 3
    out = score_product(prod(current_price=Decimal("1500")), series([3000] * 10), comp_for(), Decimal(299), Decimal(999), now=NOW)
    assert total_of(out, "margin").points <= 6  # outside the price range
    assert "Incomplete Amazon fee data" in r.risk_flags and "Unverified supplier" in r.risk_flags


def test_classification_thresholds():
    assert [classify(x) for x in (100, 80, 79, 70, 69, 55, 54, 40, 39, 0)] == [
        "EXCELLENT OPPORTUNITY", "EXCELLENT OPPORTUNITY", "STRONG OPPORTUNITY", "STRONG OPPORTUNITY",
        "MODERATE OPPORTUNITY", "MODERATE OPPORTUNITY", "WEAK OPPORTUNITY", "WEAK OPPORTUNITY", "AVOID FOR NOW", "AVOID FOR NOW"]


def test_competition_and_risk_components():
    hard = score_product(prod(), series([3000] * 10), comp_for("VERY HIGH"), Decimal(299), Decimal(999), now=NOW)
    easy = score_product(prod(), series([3000] * 10), comp_for("LOW"), Decimal(299), Decimal(999), now=NOW)
    assert total_of(easy, "competition").points - total_of(hard, "competition").points == 15
    assert "Highly competitive market" in hard.risk_flags
    risky = score_product(prod(risk_flags=["fragile", "electronic", "heavy"]), series([3000] * 10), comp_for(), Decimal(299), Decimal(999), now=NOW)
    assert total_of(risky, "shipping").points == 0 and "High return risk" in risky.risk_flags


def test_search_interest_changes_growth_weights():
    rising = [(NOW - timedelta(weeks=24 - i), 20 if i < 12 else 60) for i in range(24)]
    assert search_interest_change(rising) == 2.0
    assert search_interest_change(rising[:10]) is None
    r = score_product(prod(), series([3000] * 10), comp_for(), Decimal(299), Decimal(999), trend_points=rising, now=NOW)
    assert "search interest +200%" in total_of(r, "growth").explanation


# ---------- Google Trends CSV ----------

TRENDS_CSV = """Category: All categories

Week,drawer organiser: (India),spice rack: (India)
2026-01-04,12,<1
2026-01-11,15,3
""".encode()


def test_trends_csv_parsing():
    s = parse_trends_csv(TRENDS_CSV)
    assert s[("drawer organiser", "India")][1][1] == 15
    assert s[("spice rack", "India")][0][1] == 0  # "<1" -> 0
    with pytest.raises(ProviderError):
        parse_trends_csv(b"hello,world\n1,2\n")


# ---------- API ----------

def seed(client):
    assert client.post("/api/discovery/run", json={"source": "demo", "max_products": 500}).status_code == 200


def test_products_are_scored_after_discovery(client):
    seed(client)
    items = client.get("/api/products", params={"sort": "-score", "page_size": 200}).json()["items"]
    assert all(p["opportunity_score"] is not None and p["score_confidence"] <= 20 for p in items)  # simulated cap
    scores = [p["opportunity_score"] for p in items]
    assert scores == sorted(scores, reverse=True)
    assert all(p["competition_level"] in ("LOW", "MODERATE", "HIGH", "VERY HIGH") for p in items)
    top = items[0]["opportunity_score"]
    assert client.get("/api/products", params={"min_score": top}).json()["total"] >= 1


def test_analysis_endpoint(client):
    seed(client)
    pid = client.get("/api/products").json()["items"][0]["id"]
    a = client.get(f"/api/products/{pid}/analysis").json()
    assert a["score"]["version"] == "v3" and len(a["score"]["components"]) == 8
    assert a["competition"]["competitors"] and a["trends"]["windows"]["30"]["observations"] > 0
    assert len(a["score_history"]) == 1
    # rescoring unchanged data does not add history rows
    client.post("/api/scores/recalculate")
    assert len(client.get(f"/api/products/{pid}/analysis").json()["score_history"]) == 1


def test_hot_endpoint(client):
    seed(client)
    h = client.get("/api/hot", params={"days": 90}).json()
    keys = [l["key"] for l in h["lists"]]
    assert keys == ["trending", "bestselling", "fast_growing", "emerging", "high_demand", "seasonal", "falling_prices", "weakening"]
    trending = next(l for l in h["lists"] if l["key"] == "trending")["items"]
    assert all(i["trend"]["direction"] == "improving" and i["trend"]["rank_change"] > 0 for i in trending)
    one_day = client.get("/api/hot", params={"days": 1}).json()
    assert all(not l["items"] for l in one_day["lists"] if l["key"] != "seasonal")  # demo readings are 3 days apart
    assert client.get("/api/hot", params={"days": 5}).status_code == 422


def test_trends_import_and_link(client):
    seed(client)
    r = client.post("/api/trends/import", files={"file": ("t.csv", TRENDS_CSV, "text/csv")})
    assert r.status_code == 200 and "drawer organiser (India)" in r.json()["imported"]
    pid = client.get("/api/products", params={"q": "drawer"}).json()["items"][0]["id"]
    client.patch(f"/api/products/{pid}", json={"trend_keyword": "Drawer Organiser"})
    a = client.get(f"/api/products/{pid}/analysis").json()
    assert a["search_interest"][0]["points"][1]["value"] == 15
    kws = client.get("/api/trends/keywords").json()
    assert next(k for k in kws if k["keyword"] == "drawer organiser")["linked_products"] == 1
    assert client.post("/api/trends/import", files={"file": ("x.csv", b"a,b\n1,2", "text/csv")}).status_code == 400


def test_competitors_overview_and_fetch(client):
    seed(client)
    pid = client.get("/api/products").json()["items"][0]["id"]
    assert client.get("/api/competitors").json() == []
    client.patch(f"/api/products/{pid}", json={"status": "investigating"})
    rows = client.get("/api/competitors").json()
    assert len(rows) == 1 and rows[0]["competition"]["difficulty"]
    run = client.post(f"/api/products/{pid}/competitors/fetch").json()
    assert run["status"] == "succeeded" and run["products_updated"] >= 1
