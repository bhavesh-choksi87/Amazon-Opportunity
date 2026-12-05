"""Provider adapter interface.

Every data source (Keepa, demo, CSV import, and later SP-API, Trends, suppliers) returns
`ProductRecord`s. The discovery service only depends on this interface, so new providers can be
added without changing the core application.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Protocol


class ProviderError(Exception):
    """A provider call failed (network, quota, bad credentials, bad response)."""


class ProviderNotConfigured(ProviderError):
    """The provider needs credentials that have not been set."""


@dataclass
class HistoryPoint:
    observed_at: datetime
    price: Decimal | None = None
    sales_rank: int | None = None
    review_count: int | None = None
    rating: Decimal | None = None
    offer_count: int | None = None


@dataclass
class ProductRecord:
    asin: str
    title: str
    marketplace: str = "IN"
    url: str | None = None
    category: str | None = None
    subcategory: str | None = None
    image_url: str | None = None
    brand: str | None = None
    current_price: Decimal | None = None
    previous_price: Decimal | None = None
    sales_rank: int | None = None
    previous_sales_rank: int | None = None
    review_count: int | None = None
    rating: Decimal | None = None
    offer_count: int | None = None
    estimated_monthly_demand: int | None = None
    demand_source: str | None = None
    weight_grams: int | None = None
    length_cm: Decimal | None = None
    width_cm: Decimal | None = None
    height_cm: Decimal | None = None
    category_external_id: str | None = None
    listed_since: datetime | None = None
    data_confidence: str = "low"
    is_simulated: bool = False
    history: list[HistoryPoint] = field(default_factory=list)


DISCOVERY_MODES = ("bestsellers", "finder", "keyword")


@dataclass
class FinderFilters:
    """Product Finder criteria. All optional; prices in INR."""

    min_price: Decimal | None = None
    max_price: Decimal | None = None
    max_sales_rank: int | None = None
    min_reviews: int | None = None
    max_reviews: int | None = None
    min_rating: Decimal | None = None
    max_offers: int | None = None
    max_weight_grams: int | None = None


@dataclass
class DiscoveryRequest:
    mode: str = "bestsellers"
    categories: list[str] = field(default_factory=list)  # our 8 starting-category labels
    category_ids: list[str] = field(default_factory=list)  # specific provider category IDs (subcategories)
    keyword: str | None = None
    finder: FinderFilters = field(default_factory=FinderFilters)
    max_products: int = 50


@dataclass
class CategoryRecord:
    external_id: str
    name: str
    parent_external_id: str | None
    has_children: bool = False
    product_count: int | None = None
    is_simulated: bool = False


@dataclass
class UsageRecord:
    endpoint: str
    tokens_consumed: int | None
    tokens_left: int | None
    status_code: int | None


@dataclass
class DiscoveryResult:
    records: list[ProductRecord]
    tokens_left: int | None = None
    notes: list[str] = field(default_factory=list)
    usage: list[UsageRecord] = field(default_factory=list)


class ProductProvider(Protocol):
    name: str
    label: str

    def is_configured(self) -> bool: ...

    def discover(self, request: DiscoveryRequest) -> DiscoveryResult: ...

    def refresh(self, asins: list[str]) -> DiscoveryResult: ...

    def categories(self, parent_id: str | None) -> list[CategoryRecord]: ...
