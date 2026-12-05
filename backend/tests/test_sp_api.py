from decimal import Decimal

import httpx
import pytest
import respx

from app.integrations.base import (
    DiscoveryRequest,
    FinderFilters,
    ProviderError,
    ProviderNotConfigured,
)
from app.integrations.registry import list_sources
from app.integrations.sp_api import (
    CATALOG_PATH,
    FEES_PATH,
    LWA_TOKEN_URL,
    PRICING_PATH,
    SpApiProvider,
    _clear_token_cache,
    parse_catalog_item,
    parse_fee_estimate,
)

EP = "https://sellingpartnerapi-eu.amazon.com"
MKT = "A21TJRUUN4KGV"


def catalog_item(asin="B0SPAPI001", title="Bamboo Drawer Organiser", rank=4200):
    return {
        "asin": asin,
        "summaries": [{"marketplaceId": MKT, "itemName": title, "brand": "Acme",
                       "browseClassification": {"displayName": "Drawer Organisers", "classificationId": "5925789031"}}],
        "salesRanks": [{"marketplaceId": MKT,
                        "classificationRanks": [{"classificationId": "5925789031", "title": "Drawer Organisers", "rank": 12}],
                        "displayGroupRanks": [{"websiteDisplayGroup": "home_display_on_website", "title": "Home & Kitchen", "rank": rank}]}],
        "images": [{"marketplaceId": MKT, "images": [{"variant": "PT01", "link": "https://m.media-amazon.com/images/I/b.jpg"},
                                                      {"variant": "MAIN", "link": "https://m.media-amazon.com/images/I/a.jpg"}]}],
        "dimensions": [{"marketplaceId": MKT, "package": {
            "length": {"unit": "inches", "value": 10}, "width": {"unit": "centimeters", "value": 12.5},
            "height": {"unit": "centimeters", "value": 4}, "weight": {"unit": "pounds", "value": 1.0}}}],
    }


def pricing_entry(asin="B0SPAPI001", amount=449.0, sellers=3):
    return {"ASIN": asin, "status": "Success", "Product": {
        "CompetitivePricing": {
            "CompetitivePrices": [{"CompetitivePriceId": "1", "condition": "New",
                                   "Price": {"LandedPrice": {"CurrencyCode": "INR", "Amount": amount},
                                             "ListingPrice": {"CurrencyCode": "INR", "Amount": amount}}}],
            "NumberOfOfferListings": [{"condition": "New", "Count": sellers}, {"condition": "Any", "Count": sellers + 1}],
        },
        "SalesRankings": [{"ProductCategoryId": "kitchen_display_on_website", "Rank": 9999}],
    }}


def provider(**kw):
    return SpApiProvider(client_id="cid", client_secret="secret", refresh_token="Atzr|refresh-token-123",
                         endpoint=EP, sleep=lambda s: None, **kw)


@pytest.fixture(autouse=True)
def fresh_token_cache():
    _clear_token_cache()
    yield
    _clear_token_cache()


def mock_token():
    return respx.post(LWA_TOKEN_URL).mock(return_value=httpx.Response(200, json={"access_token": "Atza|tok", "expires_in": 3600}))


def test_parse_catalog_item_units_and_rank():
    r = parse_catalog_item(catalog_item(), MKT)
    assert r.title == "Bamboo Drawer Organiser" and r.brand == "Acme"
    assert r.sales_rank == 4200 and r.category == "Home & Kitchen" and r.subcategory == "Drawer Organisers"
    assert r.category_external_id == "5925789031"
    assert r.image_url.endswith("/a.jpg")  # MAIN image, not the first one
    assert r.length_cm == Decimal("25.40") and r.width_cm == Decimal("12.50")
    assert r.weight_grams == 454
    assert r.review_count is None and r.rating is None  # SP-API has none; never invented
    assert r.is_simulated is False


def test_not_configured():
    p = SpApiProvider(client_id="", client_secret="", refresh_token="")
    assert not p.is_configured()
    with pytest.raises(ProviderNotConfigured):
        p.discover(DiscoveryRequest(mode="keyword", keyword="organiser"))


def test_bestsellers_not_supported():
    with pytest.raises(ProviderError, match="best-seller"):
        provider().discover(DiscoveryRequest(mode="bestsellers"))


@respx.mock
def test_keyword_discovery_flow():
    token = mock_token()
    cat = respx.get(f"{EP}{CATALOG_PATH}").mock(return_value=httpx.Response(200, json={
        "items": [catalog_item(), catalog_item("B0SPAPI002", "Spice Rack", rank=None)], "pagination": {}}))
    price = respx.get(f"{EP}{PRICING_PATH}").mock(return_value=httpx.Response(200, json={
        "payload": [pricing_entry(), pricing_entry("B0SPAPI002", 299.0, 7)]}))
    p = provider()
    result = p.discover(DiscoveryRequest(mode="keyword", keyword="organiser", max_products=10))
    a, b = result.records
    assert a.current_price == Decimal("449.00") and a.offer_count == 3 and a.data_confidence == "medium"
    assert b.sales_rank == 9999  # from pricing when the catalogue had no rank
    assert token.call_count == 1
    req = cat.calls[0].request
    assert req.headers["x-amz-access-token"] == "Atza|tok"
    assert req.url.params["marketplaceIds"] == MKT and req.url.params["keywords"] == "organiser"
    assert price.calls[0].request.url.params["Asins"] == "B0SPAPI001,B0SPAPI002"
    assert any("history" in n for n in result.notes)
    # A second provider reuses the cached access token
    provider().refresh(["B0SPAPI001"])
    assert token.call_count == 1


@respx.mock
def test_finder_filters_applied_locally():
    mock_token()
    respx.get(f"{EP}{CATALOG_PATH}").mock(return_value=httpx.Response(200, json={
        "items": [catalog_item(), catalog_item("B0SPAPI002", "Spice Rack")]}))
    respx.get(f"{EP}{PRICING_PATH}").mock(return_value=httpx.Response(200, json={
        "payload": [pricing_entry(), pricing_entry("B0SPAPI002", 1299.0)]}))
    req = DiscoveryRequest(mode="finder", keyword="kitchen", category_ids=["5925789031"],
                           finder=FinderFilters(max_price=Decimal(999), max_reviews=300))
    result = provider().discover(req)
    assert [r.asin for r in result.records] == ["B0SPAPI001"]
    assert any("review" in n for n in result.notes)


@respx.mock
def test_bad_credentials_and_missing_role():
    respx.post(LWA_TOKEN_URL).mock(return_value=httpx.Response(400, json={"error": "invalid_grant"}))
    with pytest.raises(ProviderError, match="invalid_grant"):
        provider().refresh(["B0SPAPI001"])
    _clear_token_cache()
    mock_token()
    respx.get(f"{EP}{CATALOG_PATH}").mock(return_value=httpx.Response(403, json={"errors": [{"code": "Unauthorized", "message": "Access denied"}]}))
    with pytest.raises(ProviderError, match="Product Listing"):
        provider().refresh(["B0SPAPI001"])


@respx.mock
def test_rate_limit_retries_then_succeeds():
    mock_token()
    respx.get(f"{EP}{CATALOG_PATH}").mock(side_effect=[
        httpx.Response(429, json={"errors": [{"code": "QuotaExceeded"}]}),
        httpx.Response(200, json={"items": [catalog_item()]}),
    ])
    respx.get(f"{EP}{PRICING_PATH}").mock(return_value=httpx.Response(200, json={"payload": [pricing_entry()]}))
    assert len(provider().refresh(["B0SPAPI001"]).records) == 1


FEES_RESPONSE = {"payload": {"FeesEstimateResult": {"Status": "Success", "FeesEstimate": {
    "TotalFeesEstimate": {"CurrencyCode": "INR", "Amount": 129.8},
    "FeeDetailList": [
        {"FeeType": "ReferralFee", "FeeAmount": {"Amount": 60.0}, "FeePromotion": {"Amount": 0}, "TaxAmount": {"Amount": 10.8}},
        {"FeeType": "VariableClosingFee", "FeeAmount": {"Amount": 12.0}, "TaxAmount": {"Amount": 2.16}},
        {"FeeType": "FBAFees", "FeeAmount": {"Amount": 38.0}, "IncludedFeeDetailList": [
            {"FeeType": "FBAPickAndPackFee", "FeeAmount": {"Amount": 14.0}},
            {"FeeType": "FBAWeightHandlingFee", "FeeAmount": {"Amount": 24.0}}]},
    ]}}}}


def test_parse_fee_estimate_maps_to_overrides():
    est = parse_fee_estimate(FEES_RESPONSE, 500.0, fba=True)
    assert est["overrides"] == {"referral_pct": 12.0, "closing": 12.0, "pick_pack": 14.0, "weight_handling": 24.0}
    assert est["total_ex_gst"] == 110.0 and est["total_incl_gst"] == 129.8
    with pytest.raises(ProviderError, match="estimate"):
        parse_fee_estimate({"payload": {"FeesEstimateResult": {"Status": "ClientError", "Error": {"Message": "Invalid ASIN"}}}}, 500)


@respx.mock
def test_amazon_fees_endpoint(client, monkeypatch):
    # Off without credentials
    assert client.post("/api/profit/amazon-fees", json={"asin": "B0SPAPI001", "selling_price": 500}).json()["available"] is False
    from app.api.routes import profit as profit_routes

    monkeypatch.setattr(profit_routes, "SpApiProvider", lambda: provider())
    mock_token()
    route = respx.post(f"{EP}{FEES_PATH.format(asin='B0SPAPI001')}").mock(return_value=httpx.Response(200, json=FEES_RESPONSE))
    r = client.post("/api/profit/amazon-fees", json={"asin": "B0SPAPI001", "selling_price": 500, "channel": "easy_ship"})
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is True and body["overrides"]["referral_pct"] == 12.0
    assert "delivery fees" in body["note"]
    import json as _json

    sent = _json.loads(route.calls[0].request.content)["FeesEstimateRequest"]
    assert sent["MarketplaceId"] == MKT and sent["IsAmazonFulfilled"] is False
    assert sent["PriceToEstimateFees"]["ListingPrice"] == {"CurrencyCode": "INR", "Amount": 500.0}


def test_sources_list_sp_api(client):
    sp = next(s for s in list_sources() if s.name == "sp_api")
    assert sp.status == "not_configured" and "SP_API_REFRESH_TOKEN" in sp.setup
    r = client.post("/api/discovery/run", json={"source": "sp_api", "mode": "keyword", "keyword": "organiser"})
    assert r.status_code == 200 and r.json()["status"] == "failed"  # not configured: a failed run, not a crash


@respx.mock
def test_refresh_keeps_previous_reading(client, db, monkeypatch):
    from app.integrations import registry
    from app.models import Product

    monkeypatch.setattr(registry, "SpApiProvider", lambda: provider())
    mock_token()
    respx.get(f"{EP}{CATALOG_PATH}").mock(side_effect=[
        httpx.Response(200, json={"items": [catalog_item(rank=5000)]}),
        httpx.Response(200, json={"items": [catalog_item(rank=4000)]}),
    ])
    respx.get(f"{EP}{PRICING_PATH}").mock(side_effect=[
        httpx.Response(200, json={"payload": [pricing_entry(amount=499.0)]}),
        httpx.Response(200, json={"payload": [pricing_entry(amount=449.0)]}),
    ])
    r = client.post("/api/discovery/run", json={"source": "sp_api", "mode": "keyword", "keyword": "organiser"})
    assert r.json()["products_new"] == 1
    r = client.post("/api/discovery/refresh", json={"source": "sp_api"})
    assert r.json()["status"] == "succeeded" and r.json()["products_updated"] == 1
    p = db.query(Product).filter_by(asin="B0SPAPI001").one()
    assert p.data_source == "sp_api" and p.current_price == Decimal("449.00") and p.previous_price == Decimal("499.00")
    assert p.sales_rank == 4000 and p.previous_sales_rank == 5000
