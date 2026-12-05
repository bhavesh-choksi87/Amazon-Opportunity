import io

import jwt
import pytest

from app.core.config import get_settings


def seed(client):
    r = client.post("/api/discovery/run", json={"source": "demo", "max_products": 500})
    assert r.status_code == 200 and r.json()["status"] == "succeeded"


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_dashboard_and_products(client):
    seed(client)
    d = client.get("/api/dashboard").json()
    assert d["demo_mode"] is True and d["simulated_products"] == d["total_products"] > 0
    assert d["keepa_configured"] is False
    page = client.get("/api/products", params={"passes_only": True, "page_size": 5}).json()
    assert page["total"] == d["passing_filters"] and len(page["items"]) == 5
    ranks = [p["sales_rank"] for p in page["items"]]
    assert ranks == sorted(ranks)


def test_rank_change_sign(client):
    seed(client)
    for p in client.get("/api/products", params={"page_size": 200}).json()["items"]:
        if p["previous_sales_rank"] and p["sales_rank"]:
            assert p["rank_change"] == p["previous_sales_rank"] - p["sales_rank"]


def test_filters_and_search(client):
    seed(client)
    items = client.get("/api/products", params={"min_price": 300, "max_price": 500, "page_size": 200}).json()["items"]
    assert items and all(300 <= float(p["current_price"]) <= 500 for p in items)
    assert all("Yoga" in p["title"] for p in client.get("/api/products", params={"q": "yoga"}).json()["items"])
    live_only = client.get("/api/products", params={"include_simulated": False}).json()
    assert live_only["total"] == 0
    flagged = client.get("/api/products", params={"flag": "fragile"}).json()["items"]
    assert flagged and all("fragile" in p["risk_flags"] for p in flagged)


def test_product_detail_and_404(client):
    seed(client)
    pid = client.get("/api/products").json()["items"][0]["id"]
    d = client.get(f"/api/products/{pid}").json()
    assert len(d["history"]) > 10 and all(h["is_simulated"] for h in d["history"])
    assert client.get("/api/products/999999").status_code == 404


def test_export_csv(client):
    seed(client)
    r = client.get("/api/products/export.csv")
    assert r.status_code == 200 and r.text.startswith("asin,title")


def test_import_endpoint(client):
    f = io.BytesIO(b"asin,title,price\nB0IMP1,Travel Bottle,349\n")
    r = client.post("/api/discovery/import", files={"file": ("x.csv", f, "text/csv")})
    assert r.status_code == 200 and r.json()["run"]["products_new"] == 1
    bad = client.post("/api/discovery/import", files={"file": ("x.txt", io.BytesIO(b"hi"), "text/plain")})
    assert bad.status_code == 400


def test_profile_defaults_and_rescreen(client):
    seed(client)
    prof = client.get("/api/profile").json()
    assert float(prof["budget_inr"]) == 75000 and float(prof["min_price_inr"]) == 299
    before = client.get("/api/dashboard").json()["passing_filters"]
    r = client.put("/api/profile", json={**prof, "budget_inr": 60000, "max_price_inr": 400})
    assert r.status_code == 200 and float(r.json()["budget_inr"]) == 60000
    assert client.get("/api/dashboard").json()["passing_filters"] < before
    assert client.put("/api/profile", json={**prof, "min_price_inr": 900, "max_price_inr": 300}).status_code == 422


def test_sources(client):
    sources = {s["name"]: s for s in client.get("/api/sources").json()}
    assert sources["keepa"]["status"] == "not_configured" and sources["demo"]["status"] == "available"


@pytest.fixture
def auth_on(monkeypatch):
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "test-secret-that-is-long-enough-for-hs256")
    get_settings.cache_clear()
    yield "test-secret-that-is-long-enough-for-hs256"
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "")
    get_settings.cache_clear()


def test_auth_required_when_enabled(client, auth_on):
    assert client.get("/api/dashboard").status_code == 401
    bad = jwt.encode({"sub": "u1", "aud": "authenticated"}, "wrong-secret-wrong-secret-wrong-secret!", algorithm="HS256")
    assert client.get("/api/dashboard", headers={"Authorization": f"Bearer {bad}"}).status_code == 401
    good = jwt.encode({"sub": "u1", "aud": "authenticated", "email": "a@b.c"}, auth_on, algorithm="HS256")
    r = client.get("/api/dashboard", headers={"Authorization": f"Bearer {good}"})
    assert r.status_code == 200 and r.json()["demo_mode"] is False
