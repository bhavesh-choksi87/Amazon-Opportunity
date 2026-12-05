"""Database models.

Every observed number carries its provenance: `data_source` says where it came from and
`is_simulated` marks demo data, so simulated figures are never mistaken for live marketplace data.
"""
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("marketplace", "asin", name="uq_products_marketplace_asin"),
        Index("ix_products_category", "category"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    marketplace: Mapped[str] = mapped_column(String(16), default="IN")
    asin: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(120))
    subcategory: Mapped[str | None] = mapped_column(String(200))
    image_url: Mapped[str | None] = mapped_column(Text)
    brand: Mapped[str | None] = mapped_column(String(200))

    current_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    previous_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    sales_rank: Mapped[int | None] = mapped_column(Integer)
    previous_sales_rank: Mapped[int | None] = mapped_column(Integer)
    review_count: Mapped[int | None] = mapped_column(Integer)
    rating: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    offer_count: Mapped[int | None] = mapped_column(Integer)

    # Only filled when a provider that actually estimates demand supplies it.
    estimated_monthly_demand: Mapped[int | None] = mapped_column(Integer)
    demand_source: Mapped[str | None] = mapped_column(String(60))

    weight_grams: Mapped[int | None] = mapped_column(Integer)
    length_cm: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    width_cm: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    height_cm: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))

    data_source: Mapped[str] = mapped_column(String(40))
    data_confidence: Mapped[str] = mapped_column(String(10), default="low")  # low|medium|high
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)

    # Research flags, e.g. ["fragile", "electronic"]; and whether it passes the default filters
    risk_flags: Mapped[list[str]] = mapped_column(JSON, default=list)
    passes_filters: Mapped[bool] = mapped_column(Boolean, default=False)

    # Most specific category ID known for the product (e.g. Keepa catId), for category browsing
    category_external_id: Mapped[str | None] = mapped_column(String(60), index=True)

    # The user's decision on the product. Nothing is ever bought or listed automatically.
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)
    notes: Mapped[str | None] = mapped_column(Text)
    status_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # When the listing first appeared on Amazon (Keepa listedSince/trackingSince), for "new entrant" analysis
    listed_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Search phrase used to match imported search-interest (Google Trends) data
    trend_keyword: Mapped[str | None] = mapped_column(String(200))

    # Latest opportunity score, copied here for sorting and filtering (full detail in product_scores)
    opportunity_score: Mapped[int | None] = mapped_column(Integer, index=True)
    score_confidence: Mapped[int | None] = mapped_column(Integer)
    score_class: Mapped[str | None] = mapped_column(String(30))
    competition_level: Mapped[str | None] = mapped_column(String(20))

    first_discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    snapshots: Mapped[list["ProductSnapshot"]] = relationship(
        back_populates="product", cascade="all, delete-orphan", order_by="ProductSnapshot.observed_at"
    )


class ProductSnapshot(Base):
    """One observation of a product at a point in time (history for charts and trend analysis)."""

    __tablename__ = "product_snapshots"
    __table_args__ = (
        UniqueConstraint("product_id", "observed_at", "source", name="uq_snapshot_product_time_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    sales_rank: Mapped[int | None] = mapped_column(Integer)
    review_count: Mapped[int | None] = mapped_column(Integer)
    rating: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    offer_count: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(40))
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)

    product: Mapped[Product] = relationship(back_populates="snapshots")


class DiscoveryRun(Base):
    __tablename__ = "discovery_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(40))
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="running")  # running|succeeded|failed
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    products_seen: Mapped[int] = mapped_column(Integer, default=0)
    products_new: Mapped[int] = mapped_column(Integer, default=0)
    products_updated: Mapped[int] = mapped_column(Integer, default=0)
    tokens_left: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    triggered_by: Mapped[str | None] = mapped_column(String(120))


class InvestmentProfile(Base):
    __tablename__ = "investment_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(120), unique=True)
    budget_inr: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("75000"))
    business_location: Mapped[str] = mapped_column(String(120), default="Mumbai, Maharashtra")
    preferred_categories: Mapped[list[str]] = mapped_column(JSON, default=list)
    min_price_inr: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("299"))
    max_price_inr: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("999"))
    max_weight_grams: Mapped[int] = mapped_column(Integer, default=1000)
    target_margin_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("20"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    user_id: Mapped[str | None] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(80))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


PRODUCT_STATUSES = ("new", "investigating", "sample_requested", "watchlist", "rejected")


class ProductCategory(Base):
    """Amazon.in category tree as reported by a provider (Keepa category IDs, or demo categories)."""

    __tablename__ = "product_categories"
    __table_args__ = (UniqueConstraint("marketplace", "source", "external_id", name="uq_category_source_external"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    marketplace: Mapped[str] = mapped_column(String(16), default="IN")
    source: Mapped[str] = mapped_column(String(40))
    external_id: Mapped[str] = mapped_column(String(60))
    parent_external_id: Mapped[str | None] = mapped_column(String(60), index=True)
    name: Mapped[str] = mapped_column(String(200))
    path: Mapped[str | None] = mapped_column(Text)
    has_children: Mapped[bool] = mapped_column(Boolean, default=False)
    product_count: Mapped[int | None] = mapped_column(Integer)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ApiUsage(Base):
    """One call to a paid/quota-limited API, so token spend is visible."""

    __tablename__ = "api_usage"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    provider: Mapped[str] = mapped_column(String(40))
    endpoint: Mapped[str] = mapped_column(String(80))
    tokens_consumed: Mapped[int | None] = mapped_column(Integer)
    tokens_left: Mapped[int | None] = mapped_column(Integer)
    status_code: Mapped[int | None] = mapped_column(Integer)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("discovery_runs.id", ondelete="SET NULL"))


class ProductScore(Base):
    """A deterministic opportunity score calculation. A new row is stored whenever the result changes."""

    __tablename__ = "product_scores"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    version: Mapped[str] = mapped_column(String(20))
    total: Mapped[int] = mapped_column(Integer)
    confidence: Mapped[int] = mapped_column(Integer)
    completeness: Mapped[int] = mapped_column(Integer)
    classification: Mapped[str] = mapped_column(String(30))
    components: Mapped[list[dict]] = mapped_column(JSON, default=list)
    risk_flags: Mapped[list[str]] = mapped_column(JSON, default=list)
    confidence_notes: Mapped[list[str]] = mapped_column(JSON, default=list)
    missing: Mapped[list[str]] = mapped_column(JSON, default=list)


class CompetitorAnalysis(Base):
    """Latest competition analysis for a product, against tracked products in the same category."""

    __tablename__ = "competitor_analyses"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), unique=True)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    group_label: Mapped[str] = mapped_column(String(300))
    competitor_ids: Mapped[list[int]] = mapped_column(JSON, default=list)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    difficulty: Mapped[str] = mapped_column(String(20))
    difficulty_points: Mapped[int] = mapped_column(Integer)
    reasons: Mapped[list[str]] = mapped_column(JSON, default=list)
    opportunities: Mapped[list[str]] = mapped_column(JSON, default=list)
    provisional: Mapped[bool] = mapped_column(Boolean, default=False)


class SearchTrendPoint(Base):
    """Search interest (0-100, relative) for a keyword, e.g. from a Google Trends CSV export."""

    __tablename__ = "search_trends"
    __table_args__ = (UniqueConstraint("keyword", "geo", "period_start", "source", name="uq_trend_point"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    keyword: Mapped[str] = mapped_column(String(200), index=True)
    geo: Mapped[str] = mapped_column(String(40), default="India")
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    value: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(60), default="google_trends_csv")
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FeeSchedule(Base):
    """The Amazon.in fee schedule used by the profit calculator. Editable data, never hardcoded truth.
    `status` is "estimate" until the user checks the figures in Seller Central and marks them "verified"."""

    __tablename__ = "fee_schedules"

    id: Mapped[int] = mapped_column(primary_key=True)
    marketplace: Mapped[str] = mapped_column(String(16), default="IN", unique=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="estimate")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(120))


class ProfitCalculation(Base):
    """A saved profit calculation: the user's own cost inputs and the result at the time.
    The latest one for a product replaces the assumed costs in its opportunity score."""

    __tablename__ = "profit_calculations"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str | None] = mapped_column(String(120))
    name: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    inputs: Mapped[dict] = mapped_column(JSON, default=dict)
    channel: Mapped[str] = mapped_column(String(20))
    contribution: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    margin_pct: Mapped[Decimal] = mapped_column(Numeric(6, 1))
    fees_status: Mapped[str] = mapped_column(String(20))
    summary: Mapped[dict] = mapped_column(JSON, default=dict)


class ReviewDataset(Base):
    """A set of customer reviews the user uploaded (e.g. an export from an authorised tool).
    We never scrape reviews and never invent them; the source and date are always shown."""

    __tablename__ = "review_datasets"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(300))  # where the user got it, in their words
    source_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # when the data was collected
    filename: Mapped[str | None] = mapped_column(String(300))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    uploaded_by: Mapped[str | None] = mapped_column(String(120))
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    positive_count: Mapped[int] = mapped_column(Integer, default=0)  # 4-5 stars
    critical_count: Mapped[int] = mapped_column(Integer, default=0)  # 1-3 stars
    unrated_count: Mapped[int] = mapped_column(Integer, default=0)
    avg_rating: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    first_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    reviews: Mapped[list["Review"]] = relationship(back_populates="dataset", cascade="all, delete-orphan", order_by="Review.id")


class Review(Base):
    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("review_datasets.id", ondelete="CASCADE"), index=True)
    rating: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    review_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified: Mapped[bool | None] = mapped_column(Boolean)

    dataset: Mapped[ReviewDataset] = relationship(back_populates="reviews")


class AIRun(Base):
    """One Claude call made for the user: review analysis, recommendations or an investment report.
    Inputs (the facts we sent) and outputs are both stored so every AI opinion can be traced back."""

    __tablename__ = "ai_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)  # review_analysis | recommendation | investment_report
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    dataset_id: Mapped[int | None] = mapped_column(ForeignKey("review_datasets.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user_id: Mapped[str | None] = mapped_column(String(120))
    model: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), default="succeeded")  # succeeded | failed
    facts: Mapped[dict] = mapped_column(JSON, default=dict)
    output: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    used_simulated_data: Mapped[bool] = mapped_column(Boolean, default=False)


SUPPLIER_STATUSES = ("lead", "contacted", "verified", "rejected")


class Supplier(Base):
    """An Indian supplier the user is researching. Every field is something the user entered, imported or saved
    from a search result; nothing is invented. `status` stays "lead" until the user works through the verification
    checklist, and only becomes "verified" when every required check has been ticked."""

    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))  # supplier / contact name as listed
    company_name: Mapped[str | None] = mapped_column(String(200))
    website: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(80), index=True)
    state: Mapped[str | None] = mapped_column(String(80))
    address: Mapped[str | None] = mapped_column(Text)
    categories: Mapped[list[str]] = mapped_column(JSON, default=list)  # product categories they supply
    # Contact details only when publicly provided and permitted; where they came from goes in contact_source.
    contact_person: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(40))
    email: Mapped[str | None] = mapped_column(String(200))
    contact_source: Mapped[str | None] = mapped_column(String(300))
    catalogue_url: Mapped[str | None] = mapped_column(Text)
    gstin: Mapped[str | None] = mapped_column(String(20))
    # None = not known yet
    gst_invoice: Mapped[bool | None] = mapped_column(Boolean)
    custom_packaging: Mapped[bool | None] = mapped_column(Boolean)
    private_label: Mapped[bool | None] = mapped_column(Boolean)
    # The user's own 1-5 ratings, filled in as they deal with the supplier
    quality_rating: Mapped[int | None] = mapped_column(Integer)
    communication_rating: Mapped[int | None] = mapped_column(Integer)
    reliability_rating: Mapped[int | None] = mapped_column(Integer)

    status: Mapped[str] = mapped_column(String(20), default="lead", index=True)
    # {step_key: {"done": bool, "at": iso, "by": user, "note": str}}
    verification: Mapped[dict] = mapped_column(JSON, default=dict)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_contacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)

    source: Mapped[str] = mapped_column(String(40), default="manual")  # manual | csv_import | web_search | demo
    source_url: Mapped[str | None] = mapped_column(Text)  # the listing or search result it came from
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(120))

    quotes: Mapped[list["SupplierQuote"]] = relationship(
        back_populates="supplier", cascade="all, delete-orphan", order_by="SupplierQuote.quoted_at.desc()"
    )


class SupplierQuote(Base):
    """A price a supplier actually quoted to the user, for one of their products (or a product description)."""

    __tablename__ = "supplier_quotes"

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), index=True)
    item_description: Mapped[str | None] = mapped_column(Text)  # what was quoted, in the supplier's words
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))  # per unit, excluding GST
    gst_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    moq: Mapped[int | None] = mapped_column(Integer)
    sample_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    freight_per_unit: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))  # delivery to you, per unit
    lead_time_days: Mapped[int | None] = mapped_column(Integer)
    gst_invoice: Mapped[bool | None] = mapped_column(Boolean)
    custom_packaging: Mapped[bool | None] = mapped_column(Boolean)
    packaging_notes: Mapped[str | None] = mapped_column(Text)
    quoted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    quote_source: Mapped[str | None] = mapped_column(String(300))  # e.g. "WhatsApp from Ramesh, 3 Dec"
    notes: Mapped[str | None] = mapped_column(Text)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(120))

    supplier: Mapped[Supplier] = relationship(back_populates="quotes")
