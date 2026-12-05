"""Amazon.in seller fee schedule.

Amazon changes its fees often and there is no public fee API we are allowed to use, so the fee schedule
is DATA the user can edit, never hardcoded truth. The starter values below are ESTIMATES pieced together
from third-party summaries (cited in `sources`) and must be checked against Seller Central's fee pages
(https://sell.amazon.in/fees-and-pricing) before relying on them. Until the user marks the schedule
"verified", every profit result says its fees are estimates.

All money is in rupees and excludes GST; GST on fees is added separately (gst_on_fees_pct).
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

CHANNELS = ("fba", "easy_ship", "self_ship")
CHANNEL_LABELS = {"fba": "FBA (Fulfilled by Amazon)", "easy_ship": "Easy Ship", "self_ship": "Self Ship"}
ZONES = ("local", "regional", "national")

DEFAULT_SCHEDULE: dict = {
    "name": "Amazon.in starter estimates (December 2026)",
    "status": "estimate",  # estimate | verified
    "verified_at": None,
    "verified_note": None,
    "effective_note": "Includes the 16 March 2026 zero-referral change for items under ₹1,000 and the 7 September 2026 closing-fee rise, as reported by third-party sites.",
    "referral": {
        "zero_below_price": 1000,
        "note": "From 16 March 2026 Amazon charges no referral fee on items priced under ₹1,000 in 1,800+ categories, "
                "but not every category. At ₹1,000 or more the category % applies to the WHOLE price. "
                "Category rates below are pre-2026 ranges; Amazon says they fell in 2026. Check your category in Seller Central.",
        "default_pct": 12.0,
        "category_pct": {
            "Home & Kitchen": 12.0,
            "Kitchen storage": 12.0,
            "Home decor": 12.0,
            "Sports & Fitness": 10.0,
            "Pet supplies": 12.0,
            "Office products": 12.0,
            "Car accessories": 12.0,
            "Luggage & travel": 12.0,
            "Fashion": 15.0,
        },
        # Categories NOT in the zero-referral programme (unknown publicly; add them when you check)
        "zero_excluded_categories": [],
    },
    "closing": {
        "note": "FBA and Easy Ship bands are older published bands plus the 7 Sep 2026 rise (+₹1 up to ₹500, +₹3 above). "
                "Self Ship ₹20 / ₹26 are the 16 Mar 2026 figures; the bands above ₹500 for Self Ship are guesses, enter your own.",
        # [price up to (inclusive), fee]; last band uses null for "and above"
        "fba": [[250, 6], [500, 11], [1000, 23], [None, 43]],
        "easy_ship": [[250, 6], [500, 11], [1000, 23], [None, 43]],
        "self_ship": [[299, 20], [500, 26], [1000, 30], [None, 50]],
    },
    "weight_handling": {
        "note": "Older published Easy Ship slabs (pre-2026). Amazon cut Easy Ship fees by 20%+ for items under ₹300 in March 2026; "
                "that cut is NOT applied here, so low-price items may look slightly worse than reality. FBA uses the same slabs as a stand-in.",
        "easy_ship": {"first_500g": {"local": 29, "regional": 43, "national": 63},
                      "500g_to_1kg": {"local": 41, "regional": 65, "national": 97},
                      "each_extra_500g": {"local": 13, "regional": 19, "national": 31}},
        "fba": {"first_500g": {"local": 29, "regional": 43, "national": 63},
                "500g_to_1kg": {"local": 41, "regional": 65, "national": 97},
                "each_extra_500g": {"local": 13, "regional": 19, "national": 31}},
    },
    "fba": {
        "note": "Pre-2026 published ranges: pick & pack ₹11-28 per unit; storage ₹21 per cubic foot per month (₹35 in Oct-Dec peak).",
        "pick_pack": 14,
        "storage_per_cuft_month": 21,
        "storage_peak_per_cuft_month": 35,
    },
    "self_ship": {
        "note": "You pay your own courier. Typical small-parcel courier cost in India; enter your real quote.",
        "default_courier_cost": 70,
    },
    "gst_on_fees_pct": 18.0,
    "tcs_pct": 0.5,
    "tds_pct": 0.1,
    "tax_note": "18% GST is charged on every Amazon fee and is claimable as input tax credit (ITC) if you are GST-registered. "
                "Amazon also holds 0.5% GST TCS and 0.1% income-tax TDS from sales; both are credits you recover, not costs.",
    "sources": [
        {"title": "Amazon India seller fee changes 2026", "url": "https://ecomfriendly.com/blog/amazon-india-seller-fee-changes-2026", "checked": "2026-12-03"},
        {"title": "Amazon seller fees India", "url": "https://complylocal.com/blog/amazon-seller-fees-india/", "checked": "2026-12-03"},
        {"title": "Amazon seller fees India: complete breakdown (pre-2026 figures)", "url": "https://swcybernetics.in/knowledge-base/amazon-seller-fees-india-complete-breakdown", "checked": "2026-12-03"},
        {"title": "Amazon's own fee pages (check here)", "url": "https://sell.amazon.in/fees-and-pricing", "checked": None},
    ],
}


def default_schedule() -> dict:
    return copy.deepcopy(DEFAULT_SCHEDULE)


def validate_schedule(s: dict) -> list[str]:
    """Return a list of problems (empty if fine). Keeps a user edit from breaking the calculator."""
    errs = []
    try:
        if float(s["referral"]["default_pct"]) < 0 or float(s["referral"]["default_pct"]) > 50:
            errs.append("Referral default % must be 0-50")
        for k, v in s["referral"].get("category_pct", {}).items():
            if not 0 <= float(v) <= 50:
                errs.append(f"Referral % for {k} must be 0-50")
        for ch in CHANNELS:
            bands = s["closing"][ch]
            if not bands or bands[-1][0] is not None:
                errs.append(f"Closing fee bands for {ch} must end with an 'and above' band")
            for b in bands:
                if float(b[1]) < 0:
                    errs.append(f"Closing fee for {ch} cannot be negative")
        for ch in ("fba", "easy_ship"):
            for slab in ("first_500g", "500g_to_1kg", "each_extra_500g"):
                for z in ZONES:
                    if float(s["weight_handling"][ch][slab][z]) < 0:
                        errs.append(f"Weight handling {ch} {slab} {z} cannot be negative")
        for k in ("pick_pack", "storage_per_cuft_month", "storage_peak_per_cuft_month"):
            if float(s["fba"][k]) < 0:
                errs.append(f"FBA {k} cannot be negative")
        for k in ("gst_on_fees_pct", "tcs_pct", "tds_pct"):
            if not 0 <= float(s[k]) <= 40:
                errs.append(f"{k} must be 0-40")
    except (KeyError, TypeError, ValueError, IndexError) as e:
        errs.append(f"Schedule is missing or has a bad value: {e}")
    return errs


@dataclass
class FeeBreakdown:
    channel: str
    referral_pct: float
    referral: float
    closing: float
    weight_handling: float
    pick_pack: float
    storage: float
    total_ex_gst: float
    gst_on_fees: float
    notes: list[str] = field(default_factory=list)

    @property
    def total_incl_gst(self) -> float:
        return round(self.total_ex_gst + self.gst_on_fees, 2)


def referral_pct(schedule: dict, price: float, category: str | None) -> tuple[float, str]:
    r = schedule["referral"]
    excluded = {c.lower() for c in r.get("zero_excluded_categories", [])}
    cat_rates = {k.lower(): float(v) for k, v in r.get("category_pct", {}).items()}
    rate = cat_rates.get((category or "").lower(), float(r["default_pct"]))
    zero_below = r.get("zero_below_price")
    if zero_below and price < float(zero_below) and (category or "").lower() not in excluded:
        return 0.0, f"No referral fee: price is under ₹{float(zero_below):,.0f}"
    return rate, f"Referral {rate:g}% of the full price" + ("" if (category or "").lower() in cat_rates else " (default rate)")


def closing_fee(schedule: dict, channel: str, price: float) -> float:
    for upto, fee in schedule["closing"][channel]:
        if upto is None or price <= float(upto):
            return float(fee)
    return float(schedule["closing"][channel][-1][1])


def weight_handling_fee(schedule: dict, channel: str, weight_g: float, zone: str) -> float:
    if channel == "self_ship":
        return 0.0
    s = schedule["weight_handling"][channel]
    if weight_g <= 500:
        return float(s["first_500g"][zone])
    if weight_g <= 1000:
        return float(s["500g_to_1kg"][zone])
    extra = math.ceil((weight_g - 1000) / 500)
    return float(s["500g_to_1kg"][zone]) + extra * float(s["each_extra_500g"][zone])


def cubic_feet(length_cm: float, width_cm: float, height_cm: float) -> float:
    return (length_cm * width_cm * height_cm) / 28316.8


def compute_fees(
    schedule: dict,
    channel: str,
    price: float,
    category: str | None,
    weight_g: float,
    zone: str = "regional",
    volume_cuft: float = 0.0,
    storage_months: float = 1.0,
    peak_season: bool = False,
    overrides: dict | None = None,
) -> FeeBreakdown:
    """Amazon fees per unit sold through `channel`, before GST, plus GST on fees.

    `overrides` lets the user replace any computed line: referral_pct, closing, weight_handling, pick_pack, storage.
    """
    o = {k: v for k, v in (overrides or {}).items() if v is not None}
    notes = []
    if "referral_pct" in o:
        pct = float(o["referral_pct"])
        notes.append(f"Referral {pct:g}% (your figure)")
    else:
        pct, why = referral_pct(schedule, price, category)
        notes.append(why)
    referral = round(price * pct / 100, 2)
    closing = float(o.get("closing", closing_fee(schedule, channel, price)))
    wh = float(o.get("weight_handling", weight_handling_fee(schedule, channel, weight_g, zone)))
    pick_pack = float(o.get("pick_pack", schedule["fba"]["pick_pack"] if channel == "fba" else 0))
    if "storage" in o:
        storage = float(o["storage"])
    elif channel == "fba":
        rate = schedule["fba"]["storage_peak_per_cuft_month" if peak_season else "storage_per_cuft_month"]
        storage = round(volume_cuft * float(rate) * storage_months, 2)
    else:
        storage = 0.0
    if channel == "self_ship":
        notes.append("Self Ship: no Amazon weight-handling fee; your courier cost is counted separately")
    total = round(referral + closing + wh + pick_pack + storage, 2)
    gst = round(total * float(schedule["gst_on_fees_pct"]) / 100, 2)
    return FeeBreakdown(channel, pct, referral, round(closing, 2), round(wh, 2), round(pick_pack, 2), storage, total, gst, notes)
