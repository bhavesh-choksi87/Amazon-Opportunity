"""Amazon Selling Partner API (SP-API) adapter for Amazon.in.

Free for sellers who build a private ("self-authorised") app for their own account. Uses only
documented operations:

* Catalog Items 2022-04-01 `searchCatalogItems`: titles, brand, images, package size, Best Seller Rank.
* Product Pricing v0 `getCompetitivePricing`: the Buy Box (featured offer) price and number of sellers.
* Product Fees v0 `getMyFeesEstimateForASIN`: Amazon's own fee estimate for an ASIN at a price.

What SP-API does NOT give us, so other sources stay useful:
* No price or rank history: each call is one reading. History builds up as you refresh (Keepa has years of it).
* No best-seller lists and no category tree: discovery is by keyword search (optionally inside a category ID).
* No review count or star rating.

Since October 2023 SP-API needs only a Login with Amazon (LWA) access token; AWS request signing is no
longer required. India is served by the Europe endpoint; Amazon.in's marketplace ID is A21TJRUUN4KGV.
"""
from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from decimal import Decimal

import httpx

from app.core.config import get_settings
from app.integrations.base import (
    CategoryRecord,
    DiscoveryRequest,
    DiscoveryResult,
    FinderFilters,
    ProductRecord,
    ProviderError,
    ProviderNotConfigured,
    UsageRecord,
)

log = logging.getLogger(__name__)

LWA_TOKEN_URL = "https://api.amazon.com/auth/o2/token"
CATALOG_PATH = "/catalog/2022-04-01/items"
PRICING_PATH = "/products/pricing/v0/competitivePrice"
FEES_PATH = "/products/fees/v0/items/{asin}/feesEstimate"
CATALOG_INCLUDED = "summaries,salesRanks,images,dimensions"

CATALOG_PAGE_SIZE = 20  # API maximum
PRICING_BATCH = 20  # API maximum ASINs per getCompetitivePricing call
# Documented rate limits (requests per second). We space calls so a run never trips them.
MIN_INTERVAL = {"catalog": 0.5, "pricing": 2.0, "fees": 1.0}
MAX_PRODUCTS = 200  # keeps a run well inside Vercel's 300 s function limit
BUY_BOX_NEW = "1"  # CompetitivePriceId 1 = featured offer (Buy Box) for new items

# Access tokens last an hour; share one per process so every request doesn't fetch a new one.
_token_lock = threading.Lock()
_token_cache: dict[str, tuple[str, float]] = {}


def _clear_token_cache() -> None:
    with _token_lock:
        _token_cache.clear()


def _to_cm(measure: dict | None) -> Decimal | None:
    if not measure or measure.get("value") is None:
        return None
    value = Decimal(str(measure["value"]))
    unit = (measure.get("unit") or "").lower()
    if unit in ("inches", "inch", "in"):
        value *= Decimal("2.54")
    elif unit in ("millimeters", "millimetres", "mm"):
        value /= 10
    elif unit in ("meters", "metres", "m"):
        value *= 100
    return value.quantize(Decimal("0.01")) if value > 0 else None


def _to_grams(measure: dict | None) -> int | None:
    if not measure or measure.get("value") is None:
        return None
    value = Decimal(str(measure["value"]))
    unit = (measure.get("unit") or "").lower()
    factor = {"pounds": Decimal("453.592"), "pound": Decimal("453.592"), "lb": Decimal("453.592"),
              "ounces": Decimal("28.3495"), "ounce": Decimal("28.3495"), "oz": Decimal("28.3495"),
              "kilograms": Decimal(1000), "kilogram": Decimal(1000), "kg": Decimal(1000),
              "grams": Decimal(1), "gram": Decimal(1), "g": Decimal(1)}.get(unit, Decimal(1))
    grams = int((value * factor).to_integral_value())
    return grams if grams > 0 else None


def _for_marketplace(entries: list[dict] | None, marketplace_id: str) -> dict:
    for e in entries or []:
        if e.get("marketplaceId") in (None, marketplace_id):
            return e
    return {}


def parse_catalog_item(item: dict, marketplace_id: str, category_label: str | None = None) -> ProductRecord:
    """Convert one Catalog Items 2022-04-01 item into a ProductRecord (no price yet)."""
    asin = item["asin"]
    summary = _for_marketplace(item.get("summaries"), marketplace_id)
    ranks = _for_marketplace(item.get("salesRanks"), marketplace_id)
    images = _for_marketplace(item.get("images"), marketplace_id).get("images") or []
    dims = _for_marketplace(item.get("dimensions"), marketplace_id)

    # The website display group rank is the familiar "#N in Home & Kitchen"; the classification
    # rank is the narrower subcategory rank.
    group_ranks = ranks.get("displayGroupRanks") or []
    class_ranks = ranks.get("classificationRanks") or []
    sales_rank = group_ranks[0].get("rank") if group_ranks else None
    root_name = group_ranks[0].get("title") if group_ranks else None
    browse = summary.get("browseClassification") or {}
    subcategory = browse.get("displayName") or (class_ranks[0].get("title") if class_ranks else None)
    category_id = browse.get("classificationId") or (class_ranks[0].get("classificationId") if class_ranks else None)

    main = next((i for i in images if i.get("variant") == "MAIN"), images[0] if images else None)
    package = dims.get("package") or {}
    item_dims = dims.get("item") or {}
    weight = _to_grams(package.get("weight")) or _to_grams(item_dims.get("weight"))

    return ProductRecord(
        asin=asin,
        title=summary.get("itemName") or asin,
        url=f"https://www.amazon.in/dp/{asin}",
        category=category_label or root_name,
        subcategory=subcategory,
        image_url=main.get("link") if main else None,
        brand=summary.get("brand") or summary.get("brandName"),
        sales_rank=int(sales_rank) if sales_rank else None,
        weight_grams=weight,
        length_cm=_to_cm(package.get("length")),
        width_cm=_to_cm(package.get("width")),
        height_cm=_to_cm(package.get("height")),
        category_external_id=str(category_id) if category_id else None,
        data_confidence="low",
        is_simulated=False,
    )


def apply_pricing(record: ProductRecord, pricing: dict) -> None:
    """Fill price, sellers and (when the catalogue had none) rank from a getCompetitivePricing entry."""
    product = pricing.get("Product") or {}
    cp = product.get("CompetitivePricing") or {}
    prices = cp.get("CompetitivePrices") or []
    buy_box = next((p for p in prices if str(p.get("CompetitivePriceId")) == BUY_BOX_NEW), None)
    if buy_box is None:
        buy_box = next((p for p in prices if (p.get("condition") or "").lower() == "new"), None)
    if buy_box:
        price = buy_box.get("Price") or {}
        amount = (price.get("LandedPrice") or price.get("ListingPrice") or {}).get("Amount")
        if amount is not None:
            record.current_price = Decimal(str(amount)).quantize(Decimal("0.01"))
    for listing in cp.get("NumberOfOfferListings") or []:
        if (listing.get("condition") or "").lower() in ("new", "any"):
            record.offer_count = int(listing.get("Count") or 0)
            if (listing.get("condition") or "").lower() == "new":
                break
    if record.sales_rank is None:
        rankings = product.get("SalesRankings") or []
        if rankings:
            record.sales_rank = int(rankings[0].get("Rank"))


def _confidence(record: ProductRecord) -> str:
    # One reading with price and rank is useful, but without history or reviews it is never "high".
    return "medium" if record.current_price is not None and record.sales_rank is not None else "low"


def passes_finder(record: ProductRecord, f: FinderFilters) -> bool:
    """Apply Product Finder limits locally (SP-API search has no numeric filters). Unknown values pass."""
    def bad(value, limit, too_low: bool) -> bool:
        if value is None or limit is None:
            return False
        return value < limit if too_low else value > limit

    return not any((
        bad(record.current_price, f.min_price, True),
        bad(record.current_price, f.max_price, False),
        bad(record.sales_rank, f.max_sales_rank, False),
        bad(record.offer_count, f.max_offers, False),
        bad(record.weight_grams, f.max_weight_grams, False),
        bad(record.review_count, f.min_reviews, True),
        bad(record.review_count, f.max_reviews, False),
        bad(record.rating, f.min_rating, True),
    ))


# --- fee estimates -------------------------------------------------------------------------
def _money(m: dict | None) -> float:
    return float((m or {}).get("Amount") or 0)


def parse_fee_estimate(data: dict, price: float, fba: bool = False) -> dict:
    """Turn a getMyFeesEstimateForASIN response into fee lines and calculator overrides.

    Fees are taken before GST (FeeAmount minus any promotion), because the calculator adds GST itself.
    """
    result = (data.get("payload") or {}).get("FeesEstimateResult") or {}
    if result.get("Status") not in (None, "Success"):
        err = result.get("Error") or {}
        raise ProviderError(f"Amazon could not estimate fees: {err.get('Message') or err.get('Code') or result.get('Status')}")
    estimate = result.get("FeesEstimate") or {}
    lines: list[dict] = []
    for d in estimate.get("FeeDetailList") or []:
        included = d.get("IncludedFeeDetailList") or []
        parts = included if included else [d]
        for part in parts:
            amount = round(_money(part.get("FeeAmount")) - _money(part.get("FeePromotion")), 2)
            lines.append({"fee_type": part.get("FeeType") or d.get("FeeType") or "Fee",
                          "amount": amount, "tax": round(_money(part.get("TaxAmount")), 2)})

    referral = sum(x["amount"] for x in lines if "referral" in x["fee_type"].lower())
    closing = sum(x["amount"] for x in lines if "closing" in x["fee_type"].lower())
    pick_pack = sum(x["amount"] for x in lines if "pick" in x["fee_type"].lower())
    other = sum(x["amount"] for x in lines) - referral - closing - pick_pack
    overrides: dict[str, float] = {
        "referral_pct": round(referral / price * 100, 2) if price else 0.0,
        "closing": round(closing, 2),
    }
    if pick_pack:
        overrides["pick_pack"] = round(pick_pack, 2)
    if other:
        # FBA fulfilment / weight handling and anything else Amazon lists
        overrides["weight_handling"] = round(other, 2)
        if fba and "pick_pack" not in overrides:
            overrides["pick_pack"] = 0.0  # Amazon's FBA fee already includes pick & pack
    return {
        "lines": lines,
        "total_ex_gst": round(sum(x["amount"] for x in lines), 2),
        "total_incl_gst": round(_money(estimate.get("TotalFeesEstimate")), 2) or None,
        "overrides": overrides,
        "estimated_at": estimate.get("TimeOfFeesEstimation"),
    }


class SpApiProvider:
    name = "sp_api"
    label = "Amazon SP-API"

    def __init__(self, client_id: str | None = None, client_secret: str | None = None,
                 refresh_token: str | None = None, marketplace_id: str | None = None,
                 endpoint: str | None = None, client: httpx.Client | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        s = get_settings()
        self.client_id = client_id if client_id is not None else s.sp_api_client_id
        self.client_secret = client_secret if client_secret is not None else s.sp_api_client_secret
        self.refresh_token = refresh_token if refresh_token is not None else s.sp_api_refresh_token
        self.marketplace_id = marketplace_id or s.sp_api_marketplace_id
        self.endpoint = (endpoint or s.sp_api_endpoint).rstrip("/")
        self._client = client or httpx.Client(timeout=s.sp_api_timeout_seconds)
        self._sleep = sleep
        self._last_call: dict[str, float] = {}
        self.tokens_left: int | None = None  # SP-API has no token quota; kept for the shared interface
        self.usage: list[UsageRecord] = []

    def is_configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.refresh_token)

    # --- auth ------------------------------------------------------------------------------
    def _access_token(self) -> str:
        if not self.is_configured():
            raise ProviderNotConfigured("SP_API_CLIENT_ID, SP_API_CLIENT_SECRET and SP_API_REFRESH_TOKEN are not all set")
        key = f"{self.client_id}:{self.refresh_token[-12:]}"
        with _token_lock:
            cached = _token_cache.get(key)
            if cached and cached[1] > time.time() + 60:
                return cached[0]
        try:
            resp = self._client.post(LWA_TOKEN_URL, data={
                "grant_type": "refresh_token", "refresh_token": self.refresh_token,
                "client_id": self.client_id, "client_secret": self.client_secret,
            })
        except httpx.HTTPError as exc:
            raise ProviderError(f"Login with Amazon request failed: {exc}") from exc
        self.usage.append(UsageRecord("lwa/token", None, None, resp.status_code))
        if resp.status_code != 200:
            try:
                err = resp.json()
            except ValueError:
                err = {}
            raise ProviderError(
                f"Login with Amazon rejected the SP-API credentials (HTTP {resp.status_code}: "
                f"{err.get('error_description') or err.get('error') or 'check client ID, secret and refresh token'})"
            )
        data = resp.json()
        token = data["access_token"]
        with _token_lock:
            _token_cache[key] = (token, time.time() + float(data.get("expires_in", 3600)))
        return token

    # --- low-level -------------------------------------------------------------------------
    def _wait(self, bucket: str) -> None:
        last = self._last_call.get(bucket)
        if last is not None:
            gap = MIN_INTERVAL[bucket] - (time.monotonic() - last)
            if gap > 0:
                self._sleep(gap)
        self._last_call[bucket] = time.monotonic()

    def _request(self, bucket: str, method: str, path: str, *, params: dict | None = None, json: dict | None = None,
                 usage_name: str | None = None) -> dict:
        token = self._access_token()
        headers = {"x-amz-access-token": token, "user-agent": "AmazonOpportunityIntelligence/1.0 (Language=Python)"}
        for attempt in range(3):
            self._wait(bucket)
            try:
                resp = self._client.request(method, self.endpoint + path, params=params, json=json, headers=headers)
            except httpx.HTTPError as exc:
                raise ProviderError(f"SP-API request failed: {exc}") from exc
            self.usage.append(UsageRecord(usage_name or path, None, None, resp.status_code))
            if resp.status_code == 429 and attempt < 2:
                self._sleep(MIN_INTERVAL[bucket] * (2 ** (attempt + 1)))
                continue
            break
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if resp.status_code >= 400:
            errors = data.get("errors") or []
            msg = "; ".join(e.get("message") or e.get("code") or "" for e in errors) or resp.text[:200]
            if resp.status_code == 403:
                raise ProviderError(
                    f"SP-API refused access (HTTP 403: {msg}). Check that your app has the Product Listing and "
                    "Pricing roles and that you re-authorised it after adding them."
                )
            if resp.status_code == 429:
                raise ProviderError("SP-API rate limit reached; try again in a minute")
            raise ProviderError(f"SP-API HTTP {resp.status_code}: {msg}")
        return data

    # --- operations ------------------------------------------------------------------------
    def search_catalog(self, *, keywords: str | None = None, asins: list[str] | None = None,
                       classification_ids: list[str] | None = None, max_items: int = 20) -> list[dict]:
        items: list[dict] = []
        if asins:
            for i in range(0, len(asins), CATALOG_PAGE_SIZE):
                batch = asins[i : i + CATALOG_PAGE_SIZE]
                data = self._request("catalog", "GET", CATALOG_PATH, usage_name="catalog/searchCatalogItems", params={
                    "marketplaceIds": self.marketplace_id, "identifiers": ",".join(batch), "identifiersType": "ASIN",
                    "includedData": CATALOG_INCLUDED, "pageSize": CATALOG_PAGE_SIZE,
                })
                items.extend(data.get("items") or [])
            return items
        params = {"marketplaceIds": self.marketplace_id, "keywords": keywords, "includedData": CATALOG_INCLUDED,
                  "pageSize": CATALOG_PAGE_SIZE}
        if classification_ids:
            params["classificationIds"] = ",".join(classification_ids)
        while len(items) < max_items:
            data = self._request("catalog", "GET", CATALOG_PATH, params=params, usage_name="catalog/searchCatalogItems")
            batch = data.get("items") or []
            items.extend(batch)
            token = (data.get("pagination") or {}).get("nextToken")
            if not batch or not token:
                break
            params = {**params, "pageToken": token}
        return items[:max_items]

    def competitive_pricing(self, asins: list[str]) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for i in range(0, len(asins), PRICING_BATCH):
            batch = asins[i : i + PRICING_BATCH]
            data = self._request("pricing", "GET", PRICING_PATH, usage_name="pricing/getCompetitivePricing", params={
                "MarketplaceId": self.marketplace_id, "Asins": ",".join(batch), "ItemType": "Asin",
            })
            for entry in data.get("payload") or []:
                if entry.get("status", "Success") == "Success" and entry.get("ASIN"):
                    out[entry["ASIN"]] = entry
        return out

    def fee_estimate(self, asin: str, price: float, fba: bool) -> dict:
        body = {"FeesEstimateRequest": {
            "MarketplaceId": self.marketplace_id,
            "IsAmazonFulfilled": fba,
            "PriceToEstimateFees": {"ListingPrice": {"CurrencyCode": "INR", "Amount": round(float(price), 2)}},
            "Identifier": f"aoi-{asin}-{int(time.time())}",
        }}
        data = self._request("fees", "POST", FEES_PATH.format(asin=asin), json=body, usage_name="fees/getMyFeesEstimateForASIN")
        return parse_fee_estimate(data, float(price), fba)

    # --- provider interface ----------------------------------------------------------------
    def _records(self, items: list[dict], category_label: str | None = None) -> list[ProductRecord]:
        records = [parse_catalog_item(i, self.marketplace_id, category_label) for i in items if i.get("asin")]
        pricing = self.competitive_pricing([r.asin for r in records]) if records else {}
        for r in records:
            if r.asin in pricing:
                apply_pricing(r, pricing[r.asin])
            r.data_confidence = _confidence(r)
            # No history: the discovery service stores this reading as one snapshot taken now.
        return records

    def discover(self, request: DiscoveryRequest) -> DiscoveryResult:
        notes: list[str] = []
        if request.mode == "bestsellers":
            raise ProviderError(
                "Amazon SP-API has no best-seller lists. Use Keyword search, or Product finder with search words "
                "(optionally inside a category ID). Keepa can pull best-seller lists."
            )
        keyword = (request.keyword or "").strip()
        if not keyword:
            if request.mode == "finder" and request.categories:
                keyword = " ".join(request.categories[:1])
                notes.append(f"No search words given; searched for \"{keyword}\"")
            else:
                raise ProviderError("SP-API search needs search words (Amazon's catalogue search is keyword-based)")
        wanted = min(request.max_products, MAX_PRODUCTS)
        # The finder filters are applied after fetching, so look at more items than we keep.
        fetch = min(wanted * 3, MAX_PRODUCTS) if request.mode == "finder" else wanted
        items = self.search_catalog(keywords=keyword, classification_ids=request.category_ids or None, max_items=fetch)
        records = self._records(items)
        if request.mode == "finder":
            before = len(records)
            records = [r for r in records if passes_finder(r, request.finder)][:wanted]
            notes.append(f"Product finder kept {len(records)} of {before} catalogue matches")
            if any(v is not None for v in (request.finder.min_reviews, request.finder.max_reviews, request.finder.min_rating)):
                notes.append("SP-API has no review counts or ratings, so review and rating limits were not applied")
        notes.append("SP-API gives today's price and rank only; history builds up each time you refresh")
        return DiscoveryResult(records=records, notes=notes, usage=list(self.usage))

    def refresh(self, asins: list[str]) -> DiscoveryResult:
        items = self.search_catalog(asins=asins)
        records = self._records(items)
        return DiscoveryResult(records=records, notes=[f"Refreshed {len(records)} tracked products from SP-API"],
                               usage=list(self.usage))

    def categories(self, parent_id: str | None) -> list[CategoryRecord]:
        raise ProviderError("SP-API has no category tree for Amazon.in. Browse categories with Keepa or the demo data.")
