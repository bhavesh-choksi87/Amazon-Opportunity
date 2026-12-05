"""Keepa API adapter (https://keepa.com/api-docs/).

Uses only documented endpoints: /category, /bestsellers and /product. Every response reports
`tokensLeft`; we record it so token usage is visible, and stop when the quota runs out.

Keepa conventions handled here:
* Prices are integers in the smallest currency unit (paise for amazon.in). -1 means "no offer".
* Times are "Keepa minutes": unix_minutes = keepa_minutes + 21_564_000.
* `csv` holds history arrays as flat [time, value, time, value, ...] lists, indexed by type.
* A lower Best Seller Rank is better.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from decimal import Decimal

import httpx

from app.core.config import get_settings
from app.integrations.base import (
    CategoryRecord,
    DiscoveryRequest,
    DiscoveryResult,
    HistoryPoint,
    ProductRecord,
    ProviderError,
    ProviderNotConfigured,
    UsageRecord,
)
from app.integrations.categories import PREFERRED_CATEGORIES

log = logging.getLogger(__name__)

KEEPA_BASE_URL = "https://api.keepa.com"
KEEPA_TIME_OFFSET_MINUTES = 21_564_000

# Indexes into product["csv"]
CSV_AMAZON = 0
CSV_NEW = 1
CSV_SALES_RANK = 3
CSV_COUNT_NEW = 11
CSV_RATING = 16  # rating * 10, e.g. 45 = 4.5 stars
CSV_COUNT_REVIEWS = 17
CSV_BUY_BOX = 18  # buy box price incl. shipping (triples: time, price, shipping)

PRODUCT_BATCH_SIZE = 50


def keepa_minutes_to_datetime(minutes: int) -> datetime:
    return datetime.fromtimestamp((minutes + KEEPA_TIME_OFFSET_MINUTES) * 60, tz=timezone.utc)


def _pairs(series: list[int] | None, step: int = 2) -> list[tuple[int, int]]:
    """Turn a flat Keepa history list into (keepa_minutes, value) pairs."""
    if not series:
        return []
    return [(series[i], series[i + 1]) for i in range(0, len(series) - 1, step)]


def _valid(values: list[tuple[int, int]]) -> list[tuple[int, int]]:
    return [(t, v) for t, v in values if v is not None and v >= 0]


def _paise_to_inr(value: int | None) -> Decimal | None:
    if value is None or value < 0:
        return None
    return (Decimal(value) / 100).quantize(Decimal("0.01"))


def _image_url(product: dict) -> str | None:
    images_csv = product.get("imagesCSV")
    if images_csv:
        return f"https://m.media-amazon.com/images/I/{images_csv.split(',')[0]}"
    images = product.get("images") or []
    if images and isinstance(images[0], dict):
        name = images[0].get("l") or images[0].get("m")
        if name:
            return f"https://m.media-amazon.com/images/I/{name}"
    return None


def _mm_to_cm(value: int | None) -> Decimal | None:
    if not value or value <= 0:
        return None
    return (Decimal(value) / 10).quantize(Decimal("0.01"))


def parse_product(product: dict, category_label: str | None = None) -> ProductRecord:
    """Convert one Keepa product object into a ProductRecord."""
    csv = product.get("csv") or []

    def series(index: int, step: int = 2) -> list[tuple[int, int]]:
        return _valid(_pairs(csv[index] if index < len(csv) else None, step))

    # Price: prefer Buy Box, then lowest New, then Amazon's own offer.
    price_series = series(CSV_BUY_BOX, step=3) or series(CSV_NEW) or series(CSV_AMAZON)
    rank_series = series(CSV_SALES_RANK)
    review_series = series(CSV_COUNT_REVIEWS)
    rating_series = series(CSV_RATING)
    offer_series = series(CSV_COUNT_NEW)

    def last(values: list[tuple[int, int]]) -> int | None:
        return values[-1][1] if values else None

    def previous_distinct(values: list[tuple[int, int]]) -> int | None:
        if len(values) < 2:
            return None
        current = values[-1][1]
        for _, v in reversed(values[:-1]):
            if v != current:
                return v
        return None

    rating_raw = last(rating_series)
    category_tree = product.get("categoryTree") or []
    subcategory = category_tree[-1]["name"] if category_tree else None
    leaf_category_id = str(category_tree[-1]["catId"]) if category_tree and category_tree[-1].get("catId") else None
    root_name = category_tree[0]["name"] if category_tree else None

    # Merge the series into history points keyed by time.
    points: dict[int, HistoryPoint] = {}

    def add(values, attr, convert):
        for t, v in values:
            p = points.setdefault(t, HistoryPoint(observed_at=keepa_minutes_to_datetime(t)))
            setattr(p, attr, convert(v))

    add(price_series, "price", _paise_to_inr)
    add(rank_series, "sales_rank", int)
    add(review_series, "review_count", int)
    add(rating_series, "rating", lambda v: (Decimal(v) / 10).quantize(Decimal("0.01")))
    add(offer_series, "offer_count", int)

    monthly_sold = product.get("monthlySold")
    weight = product.get("packageWeight") or product.get("itemWeight")

    has_core = all(x is not None for x in (last(price_series), last(rank_series), last(review_series)))
    confidence = "high" if has_core and len(rank_series) >= 10 else ("medium" if has_core else "low")

    listed_raw = product.get("listedSince") or product.get("trackingSince")
    listed_since = keepa_minutes_to_datetime(listed_raw) if listed_raw and listed_raw > 0 else None

    asin = product["asin"]
    return ProductRecord(
        asin=asin,
        title=product.get("title") or asin,
        url=f"https://www.amazon.in/dp/{asin}",
        category=category_label or root_name,
        subcategory=subcategory,
        image_url=_image_url(product),
        brand=product.get("brand"),
        current_price=_paise_to_inr(last(price_series)),
        previous_price=_paise_to_inr(previous_distinct(price_series)),
        sales_rank=last(rank_series),
        previous_sales_rank=previous_distinct(rank_series),
        review_count=last(review_series),
        rating=(Decimal(rating_raw) / 10).quantize(Decimal("0.01")) if rating_raw is not None else None,
        offer_count=last(offer_series),
        # "monthlySold" is Amazon's own "X+ bought in past month" badge as recorded by Keepa:
        # a lower bound observed on the listing, not a modelled estimate.
        estimated_monthly_demand=monthly_sold if monthly_sold and monthly_sold > 0 else None,
        demand_source="Amazon \"bought in past month\" badge (via Keepa)" if monthly_sold and monthly_sold > 0 else None,
        weight_grams=weight if weight and weight > 0 else None,
        length_cm=_mm_to_cm(product.get("packageLength")),
        width_cm=_mm_to_cm(product.get("packageWidth")),
        height_cm=_mm_to_cm(product.get("packageHeight")),
        category_external_id=leaf_category_id,
        listed_since=listed_since,
        data_confidence=confidence,
        is_simulated=False,
        history=[points[t] for t in sorted(points)],
    )


class KeepaProvider:
    name = "keepa"
    label = "Keepa API"

    def __init__(self, api_key: str | None = None, domain_id: int | None = None, client: httpx.Client | None = None):
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.keepa_api_key
        self.domain_id = domain_id if domain_id is not None else settings.keepa_domain_id
        self._client = client or httpx.Client(base_url=KEEPA_BASE_URL, timeout=settings.keepa_timeout_seconds)
        self.tokens_left: int | None = None
        self.usage: list[UsageRecord] = []

    def is_configured(self) -> bool:
        return bool(self.api_key)

    # --- low-level -------------------------------------------------------------------------
    def _get(self, path: str, **params) -> dict:
        if not self.api_key:
            raise ProviderNotConfigured("KEEPA_API_KEY is not set")
        try:
            resp = self._client.get(path, params={"key": self.api_key, "domain": self.domain_id, **params})
        except httpx.HTTPError as exc:
            raise ProviderError(f"Keepa request failed: {exc}") from exc
        try:
            data = resp.json()
        except ValueError:
            data = {}
        if "tokensLeft" in data:
            self.tokens_left = data["tokensLeft"]
        self.usage.append(UsageRecord(path, data.get("tokensConsumed"), data.get("tokensLeft"), resp.status_code))
        if resp.status_code == 429:
            raise ProviderError(
                f"Keepa token quota exhausted (tokensLeft={self.tokens_left}, refill in {data.get('refillIn')} ms)"
            )
        if resp.status_code in (401, 402, 403):
            raise ProviderError(f"Keepa rejected the API key or subscription (HTTP {resp.status_code})")
        if resp.status_code >= 400:
            raise ProviderError(f"Keepa HTTP {resp.status_code}: {data.get('error') or resp.text[:200]}")
        if data.get("error"):
            raise ProviderError(f"Keepa error: {data['error']}")
        return data

    # --- endpoints -------------------------------------------------------------------------
    def _category_objects(self, ids: str) -> dict:
        data = self._get("/category", category=ids, parents=0)
        return data.get("categories") or {}

    def root_categories(self) -> dict[int, str]:
        return {int(cid): c.get("name", "") for cid, c in self._category_objects("0").items()}

    def categories(self, parent_id: str | None) -> list[CategoryRecord]:
        """Root categories (parent_id None) or the direct children of one category."""
        if parent_id is None:
            objs = self._category_objects("0")
        else:
            parent = self._category_objects(parent_id).get(str(parent_id)) or {}
            children = [str(c) for c in (parent.get("children") or [])]
            objs = {}
            for i in range(0, len(children), 10):  # one request per 10 children keeps responses small
                objs.update(self._category_objects(",".join(children[i : i + 10])))
        return [
            CategoryRecord(
                external_id=str(c.get("catId", cid)),
                name=c.get("name", str(cid)),
                parent_external_id=parent_id,
                has_children=bool(c.get("children")),
                product_count=c.get("productCount"),
            )
            for cid, c in objs.items()
        ]

    def bestsellers(self, category_id: int | str) -> list[str]:
        data = self._get("/bestsellers", category=category_id)
        return (data.get("bestSellersList") or {}).get("asinList") or []

    def products(self, asins: list[str], stats_days: int = 90) -> list[dict]:
        out: list[dict] = []
        for i in range(0, len(asins), PRODUCT_BATCH_SIZE):
            batch = asins[i : i + PRODUCT_BATCH_SIZE]
            data = self._get("/product", asin=",".join(batch), stats=stats_days, rating=1)
            out.extend(data.get("products") or [])
        return out

    @staticmethod
    def finder_selection(request: DiscoveryRequest, category_ids: list[int]) -> dict:
        """Build a Keepa Product Finder selection. Prices go in paise; ratings are stars x 10."""
        f = request.finder
        sel: dict = {"perPage": max(50, min(request.max_products, 10000)), "page": 0, "sort": [["current_SALES", "asc"]]}
        if category_ids:
            sel["rootCategory"] = category_ids
        if request.keyword:
            sel["title"] = request.keyword
        if f.min_price is not None:
            sel["current_NEW_gte"] = int(f.min_price * 100)
        if f.max_price is not None:
            sel["current_NEW_lte"] = int(f.max_price * 100)
        if f.max_sales_rank is not None:
            sel["current_SALES_lte"] = f.max_sales_rank
        sel["current_SALES_gte"] = 1  # only products that have a rank
        if f.min_reviews is not None:
            sel["current_COUNT_REVIEWS_gte"] = f.min_reviews
        if f.max_reviews is not None:
            sel["current_COUNT_REVIEWS_lte"] = f.max_reviews
        if f.min_rating is not None:
            sel["current_RATING_gte"] = int(f.min_rating * 10)
        if f.max_offers is not None:
            sel["current_COUNT_NEW_lte"] = f.max_offers
        if f.max_weight_grams is not None:
            sel["packageWeight_lte"] = f.max_weight_grams
        return sel

    def product_finder(self, selection: dict) -> list[str]:
        data = self._get("/query", selection=json.dumps(selection, separators=(",", ":")))
        return data.get("asinList") or []

    def search_products(self, term: str, max_products: int) -> list[dict]:
        out: list[dict] = []
        for page in range(0, 10):
            data = self._get("/search", type="product", term=term, stats=90, rating=1, page=page)
            batch = data.get("products") or []
            out.extend(batch)
            if not batch or len(out) >= max_products:
                break
        return out[:max_products]

    # --- discovery -------------------------------------------------------------------------
    def resolve_categories(self, labels: list[str]) -> dict[str, int]:
        """Map our category labels to Keepa root category IDs by name."""
        roots = self.root_categories()
        resolved: dict[str, int] = {}
        for label in labels:
            for keyword in PREFERRED_CATEGORIES.get(label, [label.lower()]):
                match = next((cid for cid, name in roots.items() if keyword in name.lower()), None)
                if match is not None:
                    resolved[label] = match
                    break
        return resolved

    def _result(self, products: list[dict], labels: dict[str, str], notes: list[str], keyword_filter: str | None = None) -> DiscoveryResult:
        records = [parse_product(p, labels.get(p.get("asin"))) for p in products if p.get("asin")]
        if keyword_filter:
            kw = keyword_filter.lower()
            records = [r for r in records if kw in r.title.lower()]
        return DiscoveryResult(records=records, tokens_left=self.tokens_left, notes=notes, usage=list(self.usage))

    def discover(self, request: DiscoveryRequest) -> DiscoveryResult:
        notes: list[str] = []
        if request.mode == "keyword":
            if not request.keyword:
                raise ProviderError("Keyword search needs a keyword")
            return self._result(self.search_products(request.keyword, request.max_products), {}, notes)

        # Category targets: explicit category IDs (subcategories) win over the 8 starting labels
        targets: dict[str, int] = {}
        if request.category_ids:
            targets = {f"category {cid}": int(cid) for cid in request.category_ids}
        else:
            labels = request.categories or list(PREFERRED_CATEGORIES)
            targets = self.resolve_categories(labels)
            missing = [lbl for lbl in labels if lbl not in targets]
            if missing:
                notes.append(f"No Amazon.in root category matched: {', '.join(missing)}")
        label_for_id = {}
        for label, cid in targets.items():
            label_for_id.setdefault(cid, label)

        if request.mode == "finder":
            ids = list(label_for_id)
            selection = self.finder_selection(request, ids if not request.category_ids else [])
            if request.category_ids:
                selection["categories_include"] = ids
            asins = self.product_finder(selection)[: request.max_products]
            notes.append(f"Product Finder matched {len(asins)} products")
            return self._result(self.products(asins), {}, notes)

        # best sellers
        per_category = max(1, request.max_products // max(1, len(label_for_id)))
        asin_to_label: dict[str, str] = {}
        for cid, label in label_for_id.items():
            for asin in self.bestsellers(cid)[:per_category]:
                asin_to_label.setdefault(asin, label if not label.startswith("category ") else None)
        return self._result(self.products(list(asin_to_label)), {a: l for a, l in asin_to_label.items() if l}, notes, request.keyword)

    def refresh(self, asins: list[str]) -> DiscoveryResult:
        return self._result(self.products(asins), {}, [f"Refreshed {len(asins)} tracked products"])
