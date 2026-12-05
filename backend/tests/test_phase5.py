"""Phase 5: review import, Claude review analysis, recommendations and reports (with a fake Claude client)."""
import re
from types import SimpleNamespace

import pytest

from app.core.config import get_settings
from app.services import ai
from app.services.advisor import RecommendationOut, ReportOut
from app.services.reviews import GroupAnalysisOut, parse_reviews

CSV = """Rating,Title,Review Text,Date,Verified Purchase
5,Love it,Sturdy and fits my drawer perfectly,2026-10-01,Yes
4,Good,Good value for money but the lid is a bit loose,2026-10-05,Yes
1,Broke,The lid cracked after two weeks of use,2026-10-07,No
2,Too small,Much smaller than the photos. The lid cracked too,2026-10-09,Yes
3,Okay,Smells of plastic when new,Reviewed in India on 12 October 2026,Yes
,No stars,Arrived in a crushed box,2026-10-10,
"""


class FakeMessages:
    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.calls = []

    def parse(self, **kw):
        self.calls.append(kw)
        if self.behaviour == "refuse":
            return SimpleNamespace(stop_reason="refusal", parsed_output=None, usage=None, model="m")
        fmt, prompt = kw["output_format"], kw["messages"][0]["content"]
        assert kw["fallbacks"] == "default" and ai.FALLBACK_BETA in kw["betas"]
        if fmt is GroupAnalysisOut:
            ids = [int(x) for x in re.findall(r"^\[(\d+)\]", prompt, re.M)]
            out = GroupAnalysisOut(summary="s", themes=[
                {"title": "Lid cracks", "category": "durability", "description": "d",
                 "review_ids": ids[:2] + [99999],  # 99999 does not exist: must be dropped
                 "excerpts": [{"review_id": ids[0], "quote": "MADE UP QUOTE"}],  # not in the review: must be replaced
                 "suggested_improvement": "thicker lid", "commercial_advantage": "fewer returns"},
                {"title": "Ghost", "category": "other", "description": "d", "review_ids": [123456], "excerpts": [],
                 "suggested_improvement": "x", "commercial_advantage": "y"},
            ])
        elif fmt is RecommendationOut:
            ids = [int(x) for x in re.findall(r'"product_id": (\d+)', prompt)]
            out = RecommendationOut(
                picks=[{"product_id": i, "headline": "h", "why": ["w"], "risks": ["r"], "first_steps": ["s"],
                        "suggested_first_order_units": 100, "confidence": "low"} for i in ids[:6]] +
                      [{"product_id": 424242, "headline": "invented", "why": [], "risks": [], "first_steps": [],
                        "suggested_first_order_units": 1, "confidence": "high"}],
                portfolio_advice="split", avoid=[{"product_id": ids[-1], "reason": "crowded"}], data_warning="simulated")
        elif fmt is ReportOut:
            out = ReportOut(verdict="watchlist", verdict_reason="thin data", summary="s", strengths=["a"],
                            risks=[{"risk": "r", "severity": "high", "mitigation": "m"}], differentiation_ideas=["d"],
                            what_to_verify=["v"], supplier_questions=["q"], sample_plan="p")
        else:
            raise AssertionError(fmt)
        return SimpleNamespace(stop_reason="end_turn", parsed_output=out, model="claude-opus-5-5",
                               usage=SimpleNamespace(input_tokens=100, output_tokens=50))


@pytest.fixture
def fake_ai(monkeypatch):
    def install(behaviour="ok"):
        msgs = FakeMessages(behaviour)
        monkeypatch.setattr(get_settings(), "anthropic_api_key", "test-key")
        monkeypatch.setattr(ai, "get_client", lambda: SimpleNamespace(beta=SimpleNamespace(messages=msgs)))
        return msgs
    return install


def _upload(client, product_id=None):
    data = {"name": "Organiser reviews", "source": "Export from my review tool", "source_date": "2026-11-30"}
    if product_id:
        data["product_id"] = str(product_id)
    return client.post("/api/reviews/datasets", data=data, files={"file": ("reviews.csv", CSV.encode(), "text/csv")})


def test_parse_reviews_flexible_headers():
    rows = parse_reviews("r.csv", CSV.encode())
    assert len(rows) == 6 and rows[0]["rating"] == 5 and rows[0]["verified"] is True
    assert rows[4]["review_date"].day == 12 and rows[5]["rating"] is None


def test_upload_counts(client):
    d = _upload(client).json()
    assert d["review_count"] == 6 and d["positive_count"] == 2 and d["critical_count"] == 3 and d["unrated_count"] == 1
    assert float(d["avg_rating"]) == 3.0 and d["source"] == "Export from my review tool"
    bad = client.post("/api/reviews/datasets", data={"name": "x", "source": "abc"}, files={"file": ("r.csv", b"foo,bar\n1,2\n", "text/csv")})
    assert bad.status_code == 422


def test_ai_off_without_key(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "")
    d = _upload(client).json()
    r = client.post(f"/api/reviews/datasets/{d['id']}/analyse")
    assert r.status_code == 503 and "ANTHROPIC_API_KEY" in r.json()["detail"]
    assert client.post("/api/ai/recommendations", json={}).status_code == 503
    assert client.get("/api/ai/status").json()["enabled"] is False


def test_review_analysis_counts_are_ours_and_quotes_verified(client, fake_ai):
    msgs = fake_ai()
    d = _upload(client).json()
    run = client.post(f"/api/reviews/datasets/{d['id']}/analyse").json()
    assert run["status"] == "succeeded" and len(msgs.calls) == 2  # critical and positive analysed separately
    crit = run["output"]["groups"]["critical"]
    assert crit["total"] == 4  # 1-3 stars + unrated
    assert [t["title"] for t in crit["themes"]] == ["Lid cracks"]  # theme with only invented IDs dropped
    t = crit["themes"][0]
    assert t["count"] == 2 and t["share_pct"] == 50.0  # invented ID 99999 not counted
    assert t["excerpts"][0]["verified_quote"] is False and "MADE UP" not in t["excerpts"][0]["quote"]
    assert run["input_tokens"] == 200


def test_refusal_is_reported_not_faked(client, fake_ai):
    fake_ai("refuse")
    d = _upload(client).json()
    run = client.post(f"/api/reviews/datasets/{d['id']}/analyse").json()
    assert run["status"] == "failed" and "declined" in run["error"] and run["output"]["groups"] == {}


def test_recommendations_validated(client, fake_ai):
    fake_ai()
    client.post("/api/discovery/run", json={"source": "demo", "max_products": 60})
    cands = client.get("/api/ai/candidates").json()
    assert 0 < len(cands) <= 20
    per = {}
    for c in cands:
        per[(c["category"], c["subcategory"])] = per.get((c["category"], c["subcategory"]), 0) + 1
    assert max(per.values()) <= 3  # not just the top sellers of one niche
    run = client.post("/api/ai/recommendations", json={"budget": 75000}).json()
    out = run["output"]
    assert run["status"] == "succeeded" and run["used_simulated_data"] is True
    assert len(out["picks"]) <= 5 and all(p["product_id"] != 424242 for p in out["picks"])
    assert out["total_first_order_cost_inr"] == pytest.approx(sum(p["estimated_first_order_cost_inr"] for p in out["picks"]))
    assert out["fits_budget"] == (out["total_first_order_cost_inr"] <= 75000)
    assert len(client.get("/api/ai/recommendations").json()) == 1


def test_investment_report(client, fake_ai):
    msgs = fake_ai()
    client.post("/api/discovery/run", json={"source": "demo", "max_products": 10})
    p = client.get("/api/products", params={"page_size": 1}).json()["items"][0]
    d = _upload(client, p["id"]).json()
    client.post(f"/api/reviews/datasets/{d['id']}/analyse")
    run = client.post(f"/api/products/{p['id']}/ai-report").json()
    assert run["output"]["verdict"] == "watchlist"
    facts = run["facts"]["product"]
    assert "SIMULATED" in facts["data"] and facts["review_themes"]["critical"][0]["theme"] == "Lid cracks"
    assert "ASSUMED" in facts["estimates"]["profit_costs"]
    assert "SIMULATED" in msgs.calls[-1]["messages"][0]["content"]
    assert len(client.get(f"/api/products/{p['id']}/ai-reports").json()) == 1
