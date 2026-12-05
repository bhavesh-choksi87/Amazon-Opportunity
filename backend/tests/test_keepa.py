from datetime import datetime, timezone
from decimal import Decimal

import httpx
import pytest
import respx

from app.integrations.base import DiscoveryRequest, ProviderError, ProviderNotConfigured
from app.integrations.keepa import KEEPA_BASE_URL, KeepaProvider, keepa_minutes_to_datetime, parse_product
from tests.fixtures import keepa_product, t3


def test_keepa_time_conversion():
    assert keepa_minutes_to_datetime(t3) == datetime(2026, 12, 1, tzinfo=timezone.utc)


def test_parse_product_fields():
    r = parse_product(keepa_product(), "Home & Kitchen")
    assert r.asin == "B0TEST0001"
    assert r.url == "https://www.amazon.in/dp/B0TEST0001"
    assert r.current_price == Decimal("499.00")  # paise -> rupees, from buy box
    assert r.previous_price == Decimal("599.00")
    assert r.sales_rank == 4000 and r.previous_sales_rank == 7000
    assert r.review_count == 210
    assert r.rating == Decimal("4.30")
    assert r.offer_count == 5
    assert r.weight_grams == 650
    assert r.length_cm == Decimal("30.00")
    assert r.image_url == "https://m.media-amazon.com/images/I/abc123.jpg"
    assert r.subcategory == "Kitchen Storage"
    assert r.estimated_monthly_demand == 300
    assert "bought in past month" in r.demand_source.replace("_", " ")
    assert r.is_simulated is False
    assert len(r.history) == 3


def test_parse_product_handles_missing_data():
    r = parse_product({"asin": "B0EMPTY", "csv": []})
    assert r.current_price is None and r.sales_rank is None
    assert r.estimated_monthly_demand is None  # never invented
    assert r.data_confidence == "low"


def test_not_configured():
    with pytest.raises(ProviderNotConfigured):
        KeepaProvider(api_key="").discover(DiscoveryRequest())


@respx.mock
def test_discover_flow_and_token_tracking():
    respx.get(f"{KEEPA_BASE_URL}/category").mock(
        return_value=httpx.Response(200, json={"tokensLeft": 100, "categories": {"976442031": {"name": "Home & Kitchen"}}})
    )
    respx.get(f"{KEEPA_BASE_URL}/bestsellers").mock(
        return_value=httpx.Response(200, json={"tokensLeft": 99, "bestSellersList": {"asinList": ["B0TEST0001", "B0TEST0002"]}})
    )
    product_route = respx.get(f"{KEEPA_BASE_URL}/product").mock(
        return_value=httpx.Response(200, json={"tokensLeft": 97, "products": [keepa_product(), keepa_product("B0TEST0002", "Spice Jar Set")]})
    )
    provider = KeepaProvider(api_key="k")
    result = provider.discover(DiscoveryRequest(categories=["Home & Kitchen", "Pet Supplies"], max_products=10))
    assert [r.asin for r in result.records] == ["B0TEST0001", "B0TEST0002"]
    assert result.tokens_left == 97
    assert any("Pet Supplies" in n for n in result.notes)
    params = product_route.calls[0].request.url.params
    assert params["domain"] == "10" and params["asin"] == "B0TEST0001,B0TEST0002"


@respx.mock
def test_quota_exhausted_raises():
    respx.get(f"{KEEPA_BASE_URL}/category").mock(return_value=httpx.Response(429, json={"tokensLeft": -5, "refillIn": 6000}))
    with pytest.raises(ProviderError, match="quota"):
        KeepaProvider(api_key="k").discover(DiscoveryRequest())


@respx.mock
def test_bad_key_raises():
    respx.get(f"{KEEPA_BASE_URL}/category").mock(return_value=httpx.Response(402, json={}))
    with pytest.raises(ProviderError, match="rejected"):
        KeepaProvider(api_key="bad").discover(DiscoveryRequest())


@respx.mock
def test_network_error_raises():
    respx.get(f"{KEEPA_BASE_URL}/category").mock(side_effect=httpx.ConnectTimeout("timeout"))
    with pytest.raises(ProviderError, match="failed"):
        KeepaProvider(api_key="k").discover(DiscoveryRequest())
