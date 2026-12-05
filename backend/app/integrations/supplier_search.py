"""Supplier web search through the Brave Search API (an authorised, paid web search API with a monthly free credit).

Results are web pages, not supplier records: the user opens them, checks them, and saves the ones worth following up
as leads. Nothing is scraped from the result pages, and contact details are never pulled out of them automatically.
"""
from __future__ import annotations

from dataclasses import dataclass

import httpx

from app.core.config import get_settings
from app.integrations.base import ProviderError

ENDPOINT = "https://api.search.brave.com/res/v1/web/search"
DIRECTORY_SITES = {
    "indiamart": "indiamart.com",
    "tradeindia": "tradeindia.com",
    "udaan": "udaan.com",
}


@dataclass
class WebResult:
    title: str
    url: str
    description: str
    site: str


def is_configured() -> bool:
    return bool(get_settings().brave_search_api_key)


def build_query(query: str, city: str | None, directory: str | None) -> str:
    q = f"{query.strip()} manufacturer supplier"
    if city:
        q += f" {city}"
    site = DIRECTORY_SITES.get(directory or "")
    if site:
        q += f" site:{site}"
    else:
        q += " India -site:amazon.in -site:flipkart.com"
    return q


def search(query: str, city: str | None = None, directory: str | None = None, count: int = 20,
           client: httpx.Client | None = None) -> tuple[list[WebResult], int]:
    """Returns (results, HTTP status). Raises ProviderError with a readable message on failure."""
    key = get_settings().brave_search_api_key
    if not key:
        raise ProviderError("Web search is off: add a BRAVE_SEARCH_API_KEY to turn it on.")
    params = {"q": build_query(query, city, directory), "country": "IN", "count": min(max(count, 1), 20),
              "text_decorations": "false", "safesearch": "moderate"}
    own = client is None
    client = client or httpx.Client(timeout=20)
    try:
        r = client.get(ENDPOINT, params=params, headers={"X-Subscription-Token": key, "Accept": "application/json"})
    except httpx.HTTPError as e:
        raise ProviderError(f"Web search failed: {e}") from e
    finally:
        if own:
            client.close()
    if r.status_code in (401, 403):
        raise ProviderError("Brave Search rejected the API key. Check BRAVE_SEARCH_API_KEY.")
    if r.status_code == 429:
        raise ProviderError("Brave Search rate limit or monthly credit reached. Try again later.")
    if r.status_code >= 400:
        raise ProviderError(f"Brave Search returned HTTP {r.status_code}.")
    data = r.json()
    out = []
    for item in (data.get("web") or {}).get("results") or []:
        url = item.get("url") or ""
        if not url.startswith(("http://", "https://")):
            continue
        host = httpx.URL(url).host.removeprefix("www.")
        out.append(WebResult(title=(item.get("title") or url)[:300], url=url,
                             description=(item.get("description") or "")[:600], site=host))
    return out, r.status_code
