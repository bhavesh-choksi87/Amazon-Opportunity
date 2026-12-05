"""Source registry: the list of data providers, their status and setup instructions.

To add a provider, implement the ProductProvider protocol (see base.py) and add it here.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.integrations import supplier_search
from app.integrations.base import ProductProvider
from app.integrations.demo import DemoProvider
from app.integrations.keepa import KeepaProvider


@dataclass
class SourceInfo:
    name: str
    label: str
    kind: str  # "live" | "import" | "simulated"
    status: str  # "configured" | "not_configured" | "available" | "planned"
    priority: int
    description: str
    setup: str
    docs_url: str | None = None


def get_provider(name: str) -> ProductProvider:
    if name == "keepa":
        return KeepaProvider()
    if name == "demo":
        return DemoProvider()
    raise KeyError(name)


def list_sources() -> list[SourceInfo]:
    keepa_ok = KeepaProvider().is_configured()
    return [
        SourceInfo(
            name="keepa",
            label="Keepa API",
            kind="live",
            status="configured" if keepa_ok else "not_configured",
            priority=1,
            description="Best-seller lists, price history, sales rank history, offers and ratings for amazon.in.",
            setup="Subscribe to a Keepa API plan, copy your private API key and set KEEPA_API_KEY in backend/.env, then restart the backend.",
            docs_url="https://keepa.com/api-docs/",
        ),
        SourceInfo(
            name="csv_import",
            label="CSV / Excel import",
            kind="import",
            status="available",
            priority=3,
            description="Import exports from Product Opportunity Explorer (Seller Central) or your own research sheets.",
            setup="Use Discovery > Import file. Needs at least ASIN and product title columns.",
        ),
        SourceInfo(
            name="sp_api",
            label="Amazon Selling Partner API / Creators API",
            kind="live",
            status="planned",
            priority=2,
            description="Catalogue and fee data permitted for sellers. Does not provide competitor sales volumes.",
            setup="Planned for a later phase; needs a registered seller account and developer approval.",
            docs_url="https://developer-docs.amazon.com/sp-api/",
        ),
        SourceInfo(
            name="google_trends",
            label="Search interest (Google Trends export)",
            kind="import",
            status="available",
            priority=4,
            description="Relative search interest (0-100) for keywords in India. You download the CSV from Google Trends and import it; nothing is scraped.",
            setup="On trends.google.com set country to India, enter up to 5 keywords, click Download (CSV) on 'Interest over time', then import it below and link a keyword to a product on its page.",
            docs_url="https://trends.google.com/trends/explore?geo=IN",
        ),
        SourceInfo(
            name="suppliers",
            label="Supplier web search (Brave Search API)",
            kind="live",
            status="configured" if supplier_search.is_configured() else "not_configured",
            priority=5,
            description="Finds Indian supplier pages (IndiaMART, TradeIndia, manufacturer sites) through an authorised web search API. "
                        "Results are saved as unverified leads only when you choose. Directory search links work without a key.",
            setup="Optional. Create a Search API key at api-dashboard.search.brave.com (Brave adds a $5 credit each month, about "
                  "1,000 searches) and set BRAVE_SEARCH_API_KEY on the backend, then redeploy.",
            docs_url="https://api-dashboard.search.brave.com/documentation/services/web-search",
        ),
        SourceInfo(
            name="supplier_import",
            label="Supplier CSV / Excel import",
            kind="import",
            status="available",
            priority=5,
            description="Import your own supplier sheet. Optional price, MOQ and ASIN columns create quotes. Everyone starts as a lead.",
            setup="Use Suppliers > Import. Needs at least a supplier or company name column.",
        ),
        SourceInfo(
            name="demo",
            label="Simulated demo data",
            kind="simulated",
            status="available",
            priority=99,
            description="Simulated products for exploring the app. Clearly labelled; not real Amazon data.",
            setup="Always available. Set SEED_DEMO_DATA=false to stop seeding it on first start.",
        ),
    ]
