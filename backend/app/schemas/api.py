from datetime import datetime
from decimal import Decimal

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    marketplace: str
    asin: str
    title: str
    url: str | None
    category: str | None
    subcategory: str | None
    image_url: str | None
    brand: str | None
    current_price: Decimal | None
    previous_price: Decimal | None
    sales_rank: int | None
    previous_sales_rank: int | None
    rank_change: int | None = Field(None, description="previous_rank - current_rank; positive = improved")
    review_count: int | None
    rating: Decimal | None
    offer_count: int | None
    estimated_monthly_demand: int | None
    demand_source: str | None
    weight_grams: int | None
    length_cm: Decimal | None
    width_cm: Decimal | None
    height_cm: Decimal | None
    data_source: str
    data_confidence: str
    is_simulated: bool
    risk_flags: list[str]
    passes_filters: bool
    category_external_id: str | None
    status: str
    notes: str | None
    status_updated_at: datetime | None
    listed_since: datetime | None
    trend_keyword: str | None
    opportunity_score: int | None
    score_confidence: int | None
    score_class: str | None
    competition_level: str | None
    first_discovered_at: datetime
    last_updated_at: datetime


class SnapshotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    observed_at: datetime
    price: Decimal | None
    sales_rank: int | None
    review_count: int | None
    rating: Decimal | None
    offer_count: int | None
    source: str
    is_simulated: bool


class ProductDetailOut(ProductOut):
    history: list[SnapshotOut]
    flag_labels: dict[str, str]


class ProductPage(BaseModel):
    items: list[ProductOut]
    total: int
    page: int
    page_size: int


class FinderIn(BaseModel):
    min_price: Decimal | None = Field(None, ge=0)
    max_price: Decimal | None = Field(None, ge=0)
    max_sales_rank: int | None = Field(None, ge=1)
    min_reviews: int | None = Field(None, ge=0)
    max_reviews: int | None = Field(None, ge=0)
    min_rating: Decimal | None = Field(None, ge=0, le=5)
    max_offers: int | None = Field(None, ge=0)
    max_weight_grams: int | None = Field(None, ge=1)


class DiscoveryRunIn(BaseModel):
    source: str = "demo"
    mode: Literal["bestsellers", "finder", "keyword"] = "bestsellers"
    categories: list[str] = []
    category_ids: list[str] = Field([], max_length=20)
    keyword: str | None = Field(None, max_length=200)
    finder: FinderIn = FinderIn()
    max_products: int = Field(50, ge=1, le=500)


class RefreshIn(BaseModel):
    source: str = "demo"
    product_ids: list[int] | None = Field(None, max_length=500)
    limit: int = Field(50, ge=1, le=500)


class ProductUpdateIn(BaseModel):
    status: Literal["new", "investigating", "sample_requested", "watchlist", "rejected"] | None = None
    notes: str | None = Field(None, max_length=5000)
    trend_keyword: str | None = Field(None, max_length=200)


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    external_id: str
    parent_external_id: str | None
    name: str
    path: str | None
    has_children: bool
    product_count: int | None
    is_simulated: bool
    tracked_products: int = 0


class CategoryLoadIn(BaseModel):
    source: str = "demo"
    parent_id: str | None = None


class UsageDay(BaseModel):
    day: str
    calls: int
    tokens_consumed: int


class UsageOut(BaseModel):
    provider: str
    tokens_left: int | None
    last_call_at: datetime | None
    days: list[UsageDay]


class DiscoveryRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    params: dict
    status: str
    started_at: datetime
    finished_at: datetime | None
    products_seen: int
    products_new: int
    products_updated: int
    tokens_left: int | None
    error: str | None


class ImportResultOut(BaseModel):
    run: DiscoveryRunOut
    warnings: list[str]


class FiltersIn(BaseModel):
    min_price: Decimal = Decimal("299")
    max_price: Decimal = Decimal("999")
    max_weight_grams: int = 1000


class ProfileIn(BaseModel):
    budget_inr: Decimal = Field(..., gt=0)
    business_location: str = "Mumbai, Maharashtra"
    preferred_categories: list[str] = []
    min_price_inr: Decimal = Field(Decimal("299"), gt=0)
    max_price_inr: Decimal = Field(Decimal("999"), gt=0)
    max_weight_grams: int = Field(1000, gt=0)
    target_margin_pct: Decimal = Field(Decimal("20"), ge=0, le=100)


class ProfileOut(ProfileIn):
    model_config = ConfigDict(from_attributes=True)
    updated_at: datetime | None = None


class SourceOut(BaseModel):
    name: str
    label: str
    kind: str
    status: str
    priority: int
    description: str
    setup: str
    docs_url: str | None


class CategoryCount(BaseModel):
    category: str
    total: int
    passing: int


class DashboardOut(BaseModel):
    total_products: int
    passing_filters: int
    simulated_products: int
    live_products: int
    categories: list[CategoryCount]
    top_rank_improvers: list[ProductOut]
    top_candidates: list[ProductOut]
    flag_counts: dict[str, int]
    status_counts: dict[str, int]
    last_run: DiscoveryRunOut | None
    demo_mode: bool
    auth_enabled: bool
    keepa_configured: bool


class ScoreComponentOut(BaseModel):
    key: str
    label: str
    points: float
    max_points: int
    explanation: str
    provisional: bool
    missing: bool


class ScoreOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    calculated_at: datetime
    version: str
    total: int
    confidence: int
    completeness: int
    classification: str
    components: list[ScoreComponentOut]
    risk_flags: list[str]
    confidence_notes: list[str]
    missing: list[str]


class ScorePoint(BaseModel):
    calculated_at: datetime
    total: int
    confidence: int


class CompetitionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    calculated_at: datetime
    group_label: str
    metrics: dict
    difficulty: str
    difficulty_points: int
    reasons: list[str]
    opportunities: list[str]
    provisional: bool
    competitors: list[ProductOut] = []


class TrendPointOut(BaseModel):
    period_start: datetime
    value: int


class SearchInterestOut(BaseModel):
    keyword: str
    geo: str
    points: list[TrendPointOut]
    change_pct: float | None


class AnalysisOut(BaseModel):
    score: ScoreOut | None
    score_history: list[ScorePoint]
    competition: CompetitionOut | None
    trends: dict
    search_interest: list[SearchInterestOut]


class HotItemOut(BaseModel):
    product: ProductOut
    trend: dict


class HotListOut(BaseModel):
    key: str
    title: str
    description: str
    items: list[HotItemOut]


class HotOut(BaseModel):
    days: int
    lists: list[HotListOut]
    products_considered: int
    products_with_enough_data: int


class TrendKeywordOut(BaseModel):
    keyword: str
    geo: str
    points: int
    first: datetime
    last: datetime
    linked_products: int


class CompetitorRowOut(BaseModel):
    product: ProductOut
    competition: CompetitionOut | None
