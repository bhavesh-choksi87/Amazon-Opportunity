"""Research screening: the brief's default filters and risk flags.

These are research filters, not guarantees of profitability. Flags are keyword- and
threshold-based heuristics, shown with the product so the reasoning is visible.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

FLAG_LABELS: dict[str, str] = {
    "fragile": "Fragile (breakage risk in shipping)",
    "electronic": "Electronic (warranty, returns and certification risk)",
    "restricted": "Possibly restricted or licence-dependent category",
    "seasonal": "Seasonal demand",
    "heavy": "Heavier than the weight limit",
    "oversize": "Large package (higher fees and storage)",
    "high_competition": "Highly competitive (many offers or entrenched reviews)",
    "price_out_of_range": "Selling price outside the target range",
    "missing_price": "No current price observed",
    "low_rating": "Low rating (possible quality or return problems)",
    "insufficient_history": "Not enough history to judge trends",
    "counterfeit_prone": "Brand-sensitive / counterfeit-prone",
}

KEYWORDS: dict[str, list[str]] = {
    "fragile": ["glass", "ceramic", "porcelain", "mirror", "crystal", "terracotta"],
    "electronic": ["electric", "usb", "rechargeable", "battery", "bluetooth", "led ", "charger", "adapter", "wireless", "lights"],
    "restricted": ["supplement", "vitamin", "multivitamin", "medicine", "ayurvedic", "cosmetic", "serum", "food", "edible", "pesticide", "knife", "seed"],
    "seasonal": ["diwali", "holi", "rakhi", "christmas", "umbrella", "raincoat", "halloween", "new year", "ganesh", "navratri"],
    "counterfeit_prone": ["original", "branded", "apple", "samsung", "nike", "adidas", "puma"],
}


@dataclass
class ScreeningFilters:
    min_price: Decimal = Decimal("299")
    max_price: Decimal = Decimal("999")
    max_weight_grams: int = 1000
    max_longest_side_cm: Decimal = Decimal("45")
    max_offers: int = 20
    max_review_count_for_entry: int = 10000
    min_rating: Decimal = Decimal("3.8")
    excluded_flags: set[str] = field(
        default_factory=lambda: {"fragile", "electronic", "restricted", "price_out_of_range", "heavy", "counterfeit_prone"}
    )


def compute_flags(
    title: str,
    category: str | None,
    price: Decimal | None,
    weight_grams: int | None,
    dims_cm: tuple[Decimal | None, Decimal | None, Decimal | None],
    offer_count: int | None,
    review_count: int | None,
    rating: Decimal | None,
    history_points: int,
    filters: ScreeningFilters,
) -> list[str]:
    text = f" {title} {category or ''} ".lower()
    flags: list[str] = []
    for flag, words in KEYWORDS.items():
        if any(w in text for w in words):
            flags.append(flag)
    if price is None:
        flags.append("missing_price")
    elif not (filters.min_price <= price <= filters.max_price):
        flags.append("price_out_of_range")
    if weight_grams is not None and weight_grams > filters.max_weight_grams:
        flags.append("heavy")
    dims = [d for d in dims_cm if d is not None]
    if dims and max(dims) > filters.max_longest_side_cm:
        flags.append("oversize")
    if (offer_count is not None and offer_count > filters.max_offers) or (
        review_count is not None and review_count > filters.max_review_count_for_entry
    ):
        flags.append("high_competition")
    if rating is not None and rating < filters.min_rating:
        flags.append("low_rating")
    if history_points < 5:
        flags.append("insufficient_history")
    return flags


def passes(flags: list[str], filters: ScreeningFilters) -> bool:
    return not any(f in filters.excluded_flags for f in flags)
