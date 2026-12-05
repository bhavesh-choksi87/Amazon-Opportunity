import json
from decimal import Decimal

import httpx
import respx
from sqlalchemy import func, select

from app.integrations.base import DiscoveryRequest, FinderFilters
from app.integrations.demo import DemoProvider
from app.integrations.keepa import KEEPA_BASE_URL, KeepaProvider, parse_product
from app.models import ApiUsage, Product
from app.services.discovery import ingest_records, refresh_products, run_discovery
from tests.fixtures import keepa_product


def seed(client):
    assert client.post("/api/discovery/run", json={"source": "demo", "max_products": 500}).status_code == 200


# ---------- Keepa: finder, keyword search, categories, usage ----------

def test_finder_selection_units():
    req = DiscoveryRequest(mode="finder", keyword="organiser", max_products=20, finder=FinderFilters(
        min_price=Decimal("299"), max_price=Decimal("999"), max_sales_rank=20000, max_reviews=500,
        min_rating=Decimal("3.8"), max_offers=10, max_weight_grams=1000))
    sel = KeepaProvider.finder_selection(req, [976442031])
    assert sel["current_NEW_gte"] == 29900 and sel["current_NEW_lte"] == 99900  # paise
    assert sel["current_RATING_gte"] == 38  # stars x 10
    assert sel["current_SALES_lte"] == 20000 and sel["current_COUNT_REVIEWS_lte"] == 500
    assert sel["current_COUNT_NEW_lte"] == 10 and sel["packageWeight_lte"] == 1000
    assert sel["rootCategory"] == [976442031] and sel["title"] == "organiser"
    assert sel["perPage"] == 50  # Keepa minimum page size


@respx.mock
def test_keepa_finder_flow_records_usage():
    respx.get(f"{KEEPA_BASE_URL}/category").mock(return_value=httpx.Response(200, json={
        "tokensLeft": 100, "tokensConsumed": 1, "categories": {"976442031": {"catId": 976442031, "name": "Home & Kitchen"}}}))
    q = respx.get(f"{KEEPA_BASE_URL}/query").mock(return_value=httpx.Response(200, json={
        "tokensLeft": 90, "tokensConsumed": 10, "asinList": ["B0TEST0001"], "totalResults": 1}))
    respx.get(f"{KEEPA_BASE_URL}/product").mock(return_value=httpx.Response(200, json={
        "tokensLeft": 88, "tokensConsumed": 2, "products": [keepa_product()]}))
    p = KeepaProvider(api_key="k")
    result = p.discover(DiscoveryRequest(mode="finder", categories=["Home & Kitchen"], finder=FinderFilters(max_reviews=300)))
    assert [r.asin for r in result.records] == ["B0TEST0001"]
    sel = json.loads(q.calls[0].request.url.params["selection"])
    assert sel["current_COUNT_REVIEWS_lte"] == 300 and sel["rootCategory"] == [976442031]
    assert [u.tokens_consumed for u in result.usage] == [1, 10, 2]
    assert result.records[0].category_external_id == "1"


@respx.mock
def test_keepa_subcategory_bestsellers_use_ids_directly():
    best = respx.get(f"{KEEPA_BASE_URL}/bestsellers").mock(return_value=httpx.Response(200, json={
        "tokensLeft": 50, "bestSellersList": {"asinList": ["B0TEST0001"]}}))
    respx.get(f"{KEEPA_BASE_URL}/product").mock(return_value=httpx.Response(200, json={"tokensLeft": 49, "products": [keepa_product()]}))
    result = KeepaProvider(api_key="k").discover(DiscoveryRequest(category_ids=["1380263031"]))
    assert best.calls[0].request.url.params["category"] == "1380263031"
    assert result.records[0].category == "Home & Kitchen"  # root from categoryTree, not a synthetic label


@respx.mock
def test_keepa_keyword_search_pages():
    route = respx.get(f"{KEEPA_BASE_URL}/search").mock(side_effect=[
        httpx.Response(200, json={"tokensLeft": 40, "products": [keepa_product("B01"), keepa_product("B02")]}),
        httpx.Response(200, json={"tokensLeft": 30, "products": []}),
    ])
    result = KeepaProvider(api_key="k").discover(DiscoveryRequest(mode="keyword", keyword="spice rack", max_products=5))
    assert [r.asin for r in result.records] == ["B01", "B02"] and route.call_count == 2
    assert route.calls[0].request.url.params["type"] == "product"


@respx.mock
def test_keepa_category_children():
    respx.get(f"{KEEPA_BASE_URL}/category").mock(side_effect=[
        httpx.Response(200, json={"categories": {"976442031": {"catId": 976442031, "name": "Home & Kitchen", "children": [11, 12]}}}),
        httpx.Response(200, json={"categories": {
            "11": {"catId": 11, "name": "Kitchen Storage", "children": [99], "productCount": 5000},
            "12": {"catId": 12, "name": "Bath", "children": []}}}),
    ])
    cats = KeepaProvider(api_key="k").categories("976442031")
    assert {(c.external_id, c.name, c.has_children, c.parent_external_id) for c in cats} == {
        ("11", "Kitchen Storage", True, "976442031"), ("12", "Bath", False, "976442031")}


@respx.mock
def test_failed_keepa_run_still_logs_usage(db, monkeypatch):
    monkeypatch.setenv("KEEPA_API_KEY", "k")
    from app.core.config import get_settings
    get_settings.cache_clear()
    try:
        respx.get(f"{KEEPA_BASE_URL}/category").mock(return_value=httpx.Response(429, json={"tokensLeft": -3, "tokensConsumed": 0}))
        run = run_discovery(db, "keepa", DiscoveryRequest())
        assert run.status == "failed"
        assert db.scalar(select(func.count()).select_from(ApiUsage).where(ApiUsage.run_id == run.id)) == 1
    finally:
        monkeypatch.setenv("KEEPA_API_KEY", "")
        get_settings.cache_clear()


# ---------- demo provider modes ----------

def test_demo_finder_filters():
    req = DiscoveryRequest(mode="finder", finder=FinderFilters(max_price=Decimal("400"), max_reviews=600), max_products=500)
    records = DemoProvider().discover(req).records
    assert records and all(r.current_price <= 400 and r.review_count <= 600 for r in records)
    ranks = [r.sales_rank for r in records]
    assert ranks == sorted(ranks)


def test_demo_subcategory_ids():
    records = DemoProvider().discover(DiscoveryRequest(category_ids=["demo:Pet Supplies/Toys"])).records
    assert records and all(r.subcategory == "Toys" for r in records)
    whole = DemoProvider().discover(DiscoveryRequest(category_ids=["demo:Pet Supplies"])).records
    assert len(whole) > len(records)


# ---------- refresh ----------

def test_refresh_adds_history_and_keeps_category(db):
    run_discovery(db, "demo", DiscoveryRequest(max_products=5))
    p = db.scalar(select(Product).order_by(Product.id))
    before = len(p.snapshots)
    run = refresh_products(db, "demo", [p.id])
    assert run.status == "succeeded" and run.products_updated == 1 and run.products_new == 0
    db.refresh(p)
    assert len(p.snapshots) == before + 1
    assert p.category_external_id.startswith("demo:")


def test_refresh_keepa_only_touches_keepa_products(db, monkeypatch):
    ingest_records(db, [parse_product(keepa_product(), "Home Organization")], "keepa")
    run_discovery(db, "demo", DiscoveryRequest(max_products=3))
    provider = KeepaProvider(api_key="k")
    monkeypatch.setattr("app.services.discovery.get_provider", lambda name: provider)
    with respx.mock:
        route = respx.get(f"{KEEPA_BASE_URL}/product").mock(
            return_value=httpx.Response(200, json={"tokensLeft": 5, "tokensConsumed": 1, "products": [keepa_product()]}))
        run = refresh_products(db, "keepa", None)
    assert route.calls[0].request.url.params["asin"] == "B0TEST0001"  # demo products not sent to Keepa
    p = db.scalar(select(Product).where(Product.asin == "B0TEST0001"))
    assert p.category == "Home Organization"  # discovery label kept on refresh
    assert run.products_updated == 1
    assert db.scalar(select(func.count()).select_from(ApiUsage).where(ApiUsage.run_id == run.id)) == 1


# ---------- API ----------

def test_categories_api(client):
    roots = client.post("/api/categories/load", json={"source": "demo"}).json()
    assert len(roots) == 8 and all(c["has_children"] and c["is_simulated"] for c in roots)
    pet = next(c for c in roots if c["name"] == "Pet Supplies")
    kids = client.post("/api/categories/load", json={"source": "demo", "parent_id": pet["external_id"]}).json()
    assert {c["name"] for c in kids} >= {"Toys", "Grooming"} and kids[0]["path"].startswith("Pet Supplies › ")
    assert client.get("/api/categories", params={"source": "demo"}).json()[0]["parent_external_id"] is None
    seed(client)
    roots = client.get("/api/categories", params={"source": "demo"}).json()
    assert next(c for c in roots if c["name"] == "Pet Supplies")["tracked_products"] == 6
    assert client.post("/api/categories/load", json={"source": "keepa"}).status_code == 502  # no key


def test_run_modes_api(client):
    r = client.post("/api/discovery/run", json={"source": "demo", "mode": "finder", "finder": {"max_price": 350}})
    assert r.status_code == 200 and r.json()["params"]["finder"] == {"max_price": "350"}
    assert client.post("/api/discovery/run", json={"source": "demo", "mode": "keyword"}).status_code == 422
    r = client.post("/api/discovery/run", json={"source": "demo", "mode": "keyword", "keyword": "yoga"})
    assert r.json()["products_new"] == 1
    assert client.post("/api/discovery/run", json={"source": "demo", "finder": {"min_rating": 9}}).status_code == 422


def test_status_and_notes(client):
    seed(client)
    pid = client.get("/api/products").json()["items"][0]["id"]
    r = client.patch(f"/api/products/{pid}", json={"status": "investigating", "notes": "Check MOQ"})
    assert r.status_code == 200 and r.json()["status"] == "investigating" and r.json()["notes"] == "Check MOQ"
    assert client.get("/api/products", params={"status": "shortlisted"}).json()["total"] == 1
    assert client.patch(f"/api/products/{pid}", json={"status": "bought"}).status_code == 422
    total = client.get("/api/products").json()["total"]
    client.patch(f"/api/products/{pid}", json={"status": "rejected"})
    assert client.get("/api/products").json()["total"] == total - 1  # hidden by default
    assert client.get("/api/products", params={"status": "rejected"}).json()["total"] == 1
    assert client.get("/api/products", params={"include_rejected": True}).json()["total"] == total
    d = client.get("/api/dashboard").json()
    assert d["status_counts"]["rejected"] == 1 and d["total_products"] == total - 1


def test_new_filters(client):
    seed(client)
    items = client.get("/api/products", params={"min_reviews": 100, "max_reviews": 700, "min_rating": 4, "page_size": 200}).json()["items"]
    assert items and all(100 <= p["review_count"] <= 700 and float(p["rating"]) >= 4 for p in items)
    items = client.get("/api/products", params={"max_side_cm": 20, "page_size": 200}).json()["items"]
    assert items and all(max(float(p["length_cm"]), float(p["width_cm"]), float(p["height_cm"])) <= 20 for p in items)
    items = client.get("/api/products", params={"category_id": "demo:Pet Supplies", "page_size": 200}).json()["items"]
    assert len(items) == 6 and all(p["category"] == "Pet Supplies" for p in items)
    subs = client.get("/api/products/subcategories", params={"category": "Pet Supplies"}).json()
    assert "Toys" in subs
    assert client.get("/api/products", params={"min_demand": 1}).json()["total"] == 0  # demo never has demand
    assert client.get("/api/products", params={"confidence": "low"}).json()["total"] == 49


def test_compare(client):
    seed(client)
    ids = [p["id"] for p in client.get("/api/products", params={"page_size": 5}).json()["items"]]
    out = client.get("/api/products/compare", params={"ids": ",".join(map(str, ids))}).json()
    assert [p["id"] for p in out] == ids[:4] and all(p["history"] for p in out)
    assert client.get("/api/products/compare", params={"ids": "x"}).status_code == 422


def test_refresh_and_usage_api(client):
    seed(client)
    r = client.post("/api/discovery/refresh", json={"source": "demo", "limit": 10})
    assert r.status_code == 200 and r.json()["products_updated"] == 10
    assert client.post("/api/discovery/refresh", json={"source": "keepa"}).json()["status"] == "succeeded"  # nothing to refresh
    assert client.get("/api/usage").json() == []  # demo uses no tokens


def test_category_filter_includes_loaded_descendants(db, client):
    from app.models import ProductCategory
    db.add_all([
        ProductCategory(source="keepa", external_id="100", name="Home & Kitchen", parent_external_id=None, has_children=True),
        ProductCategory(source="keepa", external_id="1", name="Kitchen Storage", parent_external_id="100"),
    ])
    db.commit()
    ingest_records(db, [parse_product(keepa_product(), "Home & Kitchen")], "keepa")  # leaf catId "1"
    assert client.get("/api/products", params={"category_id": "100"}).json()["total"] == 1
    assert client.get("/api/products", params={"category_id": "999"}).json()["total"] == 0
    roots = client.get("/api/categories", params={"source": "keepa"}).json()
    assert roots[0]["tracked_products"] == 1
