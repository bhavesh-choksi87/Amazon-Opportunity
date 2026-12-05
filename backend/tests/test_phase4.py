"""Phase 4: fee schedule, profit calculator, scenarios, and the score's margin part."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.services.fees import closing_fee, compute_fees, default_schedule, referral_pct, validate_schedule, weight_handling_fee
from app.services.profit import ProfitInputs, calculate, full_analysis
from app.services.scoring import margin_points, score_product
from app.services.trends import Point

S = default_schedule()


def test_starter_schedule_is_an_estimate_with_sources():
    assert S["status"] == "estimate" and len(S["sources"]) >= 3
    assert any("sell.amazon.in" in s["url"] for s in S["sources"])
    assert validate_schedule(S) == []


def test_zero_referral_below_1000_and_full_rate_at_1000():
    assert referral_pct(S, 999, "Home & Kitchen")[0] == 0
    assert referral_pct(S, 1000, "Home & Kitchen")[0] == 12
    s = default_schedule()
    s["referral"]["zero_excluded_categories"] = ["Fashion"]
    assert referral_pct(s, 500, "Fashion")[0] == 15  # excluded categories pay below ₹1,000 too
    f = compute_fees(S, "easy_ship", 1049, "Home & Kitchen", 400)
    assert f.referral == pytest.approx(125.88)  # 12% of the WHOLE price


def test_closing_and_weight_slabs():
    assert closing_fee(S, "fba", 250) == 6 and closing_fee(S, "fba", 499) == 11 and closing_fee(S, "fba", 999) == 23
    assert closing_fee(S, "self_ship", 299) == 20 and closing_fee(S, "self_ship", 450) == 26
    assert weight_handling_fee(S, "easy_ship", 400, "local") == 29
    assert weight_handling_fee(S, "easy_ship", 800, "national") == 97
    assert weight_handling_fee(S, "easy_ship", 1600, "regional") == 65 + 2 * 19
    assert weight_handling_fee(S, "self_ship", 800, "national") == 0


def test_worked_example_by_hand():
    # ₹599 incl. 18% GST; buy at ₹180 ex GST; Easy Ship, regional, 400 g; default packaging etc.
    r = calculate(ProfitInputs(selling_price=599, purchase_cost=180, weight_grams=400, category="Home & Kitchen"), S)
    assert r.price_ex_gst == pytest.approx(507.63)       # 599 / 1.18
    assert r.landed_cost == 204                           # 180 + 10 transport + 12 packaging + 2 labels
    assert r.amazon_fees == 66                            # 0 referral + 23 closing + 43 weight handling
    assert r.fees["gst_on_fees"] == pytest.approx(11.88)  # 18% of 66, recoverable with ITC
    assert r.ads_per_order == pytest.approx(59.9)         # 10% of price default
    assert r.return_allowance == pytest.approx(3.3)       # 5% x (43 + 23)
    assert r.damage_allowance == pytest.approx(4.08)      # 2% x 204
    assert r.contribution == pytest.approx(170.35)
    assert r.margin_pct == 33.6 and r.meets_target
    assert r.break_even_acos_pct == pytest.approx(38.4)   # (170.35 + 59.9) / 599
    assert r.break_even_units == 30                       # ₹5,000 launch costs / 170.35
    assert r.working_capital == pytest.approx(58270)      # 200 x (180 + 32.40 GST + 24) + 5000 + 59.9 x 100
    be = r.break_even_price
    assert be is not None and be < 599
    assert calculate(ProfitInputs(selling_price=be, purchase_cost=180, weight_grams=400), S, False).contribution >= 0
    assert calculate(ProfitInputs(selling_price=be - 1, purchase_cost=180, weight_grams=400), S, False).contribution < 0


def test_no_itc_makes_gst_a_cost():
    with_itc = calculate(ProfitInputs(selling_price=599, purchase_cost=180, weight_grams=400), S, False)
    without = calculate(ProfitInputs(selling_price=599, purchase_cost=180, weight_grams=400, itc_claimable=False), S, False)
    assert without.contribution == pytest.approx(with_itc.contribution - 180 * 0.18 - 66 * 0.18 - 0.02 * 180 * 0.18, abs=0.02)


def test_channels_and_scenarios():
    a = full_analysis(ProfitInputs(selling_price=599, purchase_cost=180, weight_grams=400), S)
    assert [c["channel"] for c in a["channels"]] == ["fba", "easy_ship", "self_ship"]
    sc = {s["key"]: s["result"] for s in a["scenarios"]}
    assert sc["conservative"]["contribution"] < sc["expected"]["contribution"] < sc["optimistic"]["contribution"]
    assert sc["expected"] == a["result"]
    assert a["fees_status"] == "estimate" and "not taxable profit" in a["disclaimer"]
    assert any("ESTIMATES" in w for w in a["result"]["warnings"])


def test_overrides_and_sourcing_warning():
    r = calculate(ProfitInputs(selling_price=599, purchase_cost=400, fee_overrides={"closing": 0, "weight_handling": 10}), S, False)
    assert r.amazon_fees == 10
    assert any("20-35%" in w for w in r.warnings)


def test_margin_points_scale():
    assert margin_points(40) == 20 and margin_points(20) == 13 and margin_points(5) == 2 and margin_points(-3) == 0


NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def _prod(**kw):
    base = dict(id=1, category="Home & Kitchen", subcategory="Storage", category_external_id="c1", is_simulated=False,
                current_price=Decimal("599"), sales_rank=3000, review_count=200, rating=Decimal("4.2"), offer_count=3,
                brand="A", listed_since=None, weight_grams=400, length_cm=Decimal(20), estimated_monthly_demand=None,
                demand_source=None, risk_flags=[], data_source="keepa", snapshots=[])
    base.update(kw)
    return SimpleNamespace(**base)


def test_score_uses_saved_calculation_and_verified_fees():
    pts = [Point(NOW - timedelta(days=3 * (9 - i)), Decimal("599"), 3000, 100 + i) for i in range(10)]
    assumed = score_product(_prod(), pts, None, Decimal(299), Decimal(999), now=NOW)
    saved = {"margin_pct": 38.0, "channel": "easy_ship", "channel_label": "Easy Ship"}
    verified = {**default_schedule(), "status": "verified"}
    real = score_product(_prod(), pts, None, Decimal(299), Decimal(999), now=NOW, schedule=verified, saved_calc=saved)
    m = next(c for c in real.components if c.key == "margin")
    assert m.points == 20 and not m.provisional and "saved profit calculation" in m.explanation
    assert real.confidence > assumed.confidence
    assert "Incomplete Amazon fee data" not in real.risk_flags
    low = score_product(_prod(), pts, None, Decimal(299), Decimal(999), now=NOW, saved_calc={**saved, "margin_pct": 8.0})
    assert "Low profit margin" in low.risk_flags


# ---------- API ----------

def _seed(client):
    client.post("/api/discovery/run", json={"source": "demo", "max_products": 10})
    return client.get("/api/products", params={"page_size": 1}).json()["items"][0]


def test_fee_schedule_edit_verify_and_reset(client):
    f = client.get("/api/fees").json()
    assert f["status"] == "estimate"
    data = f["data"]
    data["referral"]["default_pct"] = 9.5
    bad = {**data, "closing": {**data["closing"], "fba": [[250, 6]]}}
    assert client.put("/api/fees", json={"data": bad}).status_code == 422
    r = client.put("/api/fees", json={"data": data, "status": "verified", "verified_note": "Checked Seller Central"}).json()
    assert r["status"] == "verified" and r["data"]["referral"]["default_pct"] == 9.5 and r["data"]["verified_at"]
    assert client.post("/api/fees/reset").json()["status"] == "estimate"


def test_calculate_and_save_updates_score(client):
    p = _seed(client)
    d = client.get("/api/profit/defaults", params={"product_id": p["id"]}).json()
    assert d["inputs"]["purchase_cost"] == pytest.approx(float(p["current_price"]) * 0.3, abs=0.01)
    calc = client.post("/api/profit/calculate", json={**d["inputs"], "channel": "fba"}).json()
    assert calc["result"]["channel"] == "fba" and len(calc["scenarios"]) == 3
    before = client.get(f"/api/products/{p['id']}/analysis").json()["score"]
    body = {**d["inputs"], "purchase_cost": round(float(p["current_price"]) * 0.15, 2), "name": "Supplier quote"}
    saved = client.post(f"/api/products/{p['id']}/profit", json=body).json()
    assert saved["saved"]["name"] == "Supplier quote"
    after = client.get(f"/api/products/{p['id']}/analysis").json()["score"]
    m_after = next(c for c in after["components"] if c["key"] == "margin")
    assert "saved profit calculation" in m_after["explanation"]
    assert after["confidence"] >= before["confidence"]
    pp = client.get(f"/api/products/{p['id']}/profit").json()
    assert pp["uses_saved_inputs"] and pp["saved"][0]["inputs"]["purchase_cost"] == body["purchase_cost"]
    assert len(client.get("/api/profit/saved").json()) == 1
    assert client.delete(f"/api/profit/{saved['saved']['id']}").status_code == 200
    assert not client.get(f"/api/products/{p['id']}/profit").json()["uses_saved_inputs"]


def test_calculate_validates_input(client):
    assert client.post("/api/profit/calculate", json={"selling_price": -5, "purchase_cost": 10}).status_code == 422
    assert client.post("/api/profit/calculate", json={"selling_price": 500, "purchase_cost": 10, "channel": "drone"}).status_code == 422
