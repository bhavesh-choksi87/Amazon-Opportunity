"""Profitability calculator (brief, Module 5).

Plain rules:
* The selling price on Amazon.in INCLUDES product GST. We take that GST out first (price_ex_gst); it belongs
  to the government, not to you.
* If you can claim input tax credit (ITC), the GST you pay on stock and on Amazon fees comes back to you, so costs
  are counted WITHOUT GST. If you cannot, that GST is a real cost and is added in.
* GST TCS (0.5%) and TDS (0.1%) that Amazon holds are credits you recover later. They tie up cash but are not costs.
* "Contribution" = what each sale leaves after all variable costs. It is NOT taxable profit: income tax,
  your fixed costs and accounting adjustments still apply. Confirm tax settings with a chartered accountant.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field, replace

from app.services.fees import CHANNEL_LABELS, CHANNELS, FeeBreakdown, compute_fees, cubic_feet

DEFAULT_WEIGHT_G = 500
SOURCING_BAND = (0.20, 0.35)  # brief: sourcing cost should be 20-35% of the selling price


@dataclass
class ProfitInputs:
    selling_price: float
    purchase_cost: float  # per unit, excluding GST
    category: str | None = None
    channel: str = "easy_ship"
    zone: str = "regional"
    product_gst_pct: float = 18.0
    purchase_gst_pct: float = 18.0
    itc_claimable: bool = True
    inbound_transport: float = 10.0
    packaging: float = 12.0
    labelling: float = 2.0
    weight_grams: float | None = None
    length_cm: float | None = None
    width_cm: float | None = None
    height_cm: float | None = None
    storage_months: float = 1.0
    peak_season: bool = False
    self_ship_courier_cost: float | None = None
    ads_per_order: float | None = None  # None -> 10% of the selling price (a typical launch figure)
    return_rate_pct: float = 5.0
    return_cost_each: float | None = None  # None -> the shipping cost again (outbound fee is lost, return comes back)
    damage_rate_pct: float = 2.0
    other_costs: float = 0.0
    monthly_units: float = 100.0  # YOUR assumption; never filled from invented sales data
    order_quantity: int = 200
    launch_costs: float = 5000.0  # samples, photos, listing setup
    fixed_monthly_costs: float = 0.0
    target_margin_pct: float = 20.0
    budget: float | None = None
    fee_overrides: dict = field(default_factory=dict)


@dataclass
class ProfitResult:
    channel: str
    channel_label: str
    selling_price: float
    price_ex_gst: float
    output_gst: float
    purchase_cost: float
    purchase_gst: float
    landed_cost: float
    fees: dict
    amazon_fees: float  # as counted in costs (with GST if no ITC)
    shipping_cost: float  # self-ship courier
    ads_per_order: float
    return_allowance: float
    damage_allowance: float
    other_costs: float
    variable_cost: float
    contribution: float
    contribution_before_ads: float
    margin_pct: float  # of price excluding GST
    meets_target: bool
    monthly_units: float
    monthly_revenue: float  # incl GST, what customers pay
    monthly_contribution: float
    break_even_price: float | None
    break_even_units: int | None  # units to pay back launch costs
    monthly_break_even_units: int | None  # units per month to cover fixed monthly costs
    inventory_investment: float
    working_capital: float
    fits_budget: bool | None
    return_on_inventory_pct: float | None  # contribution per unit / landed cost per unit
    monthly_return_on_inventory_pct: float | None
    months_of_stock: float | None
    break_even_acos_pct: float | None
    cash_held_per_unit: float  # TCS + TDS, recovered later
    sourcing_pct: float
    warnings: list[str]
    assumptions: list[str]


def _r(x: float) -> float:
    return round(x + 0.0, 2)


def calculate(inp: ProfitInputs, schedule: dict, with_break_even: bool = True) -> ProfitResult:
    if inp.channel not in CHANNELS:
        raise ValueError(f"Unknown channel {inp.channel}")
    warnings, assumptions = [], []
    price = float(inp.selling_price)
    price_ex = price / (1 + inp.product_gst_pct / 100)
    out_gst = price - price_ex

    weight = inp.weight_grams
    if weight is None:
        weight = DEFAULT_WEIGHT_G
        assumptions.append(f"Weight unknown: assumed {DEFAULT_WEIGHT_G} g packed")
    vol = 0.0
    if inp.length_cm and inp.width_cm and inp.height_cm:
        vol = cubic_feet(inp.length_cm, inp.width_cm, inp.height_cm)
    elif inp.channel == "fba":
        vol = 0.1
        assumptions.append("Package size unknown: assumed 0.1 cubic feet for storage")

    fb: FeeBreakdown = compute_fees(schedule, inp.channel, price, inp.category, weight, inp.zone, vol,
                                    inp.storage_months, inp.peak_season, inp.fee_overrides)

    purchase_gst = inp.purchase_cost * inp.purchase_gst_pct / 100
    landed = inp.purchase_cost + inp.inbound_transport + inp.packaging + inp.labelling
    fees_counted = fb.total_ex_gst
    if not inp.itc_claimable:
        landed += purchase_gst
        fees_counted += fb.gst_on_fees
        assumptions.append("No input tax credit: GST on stock and on Amazon fees counted as costs")

    shipping = 0.0
    if inp.channel == "self_ship":
        shipping = inp.self_ship_courier_cost if inp.self_ship_courier_cost is not None else float(schedule["self_ship"]["default_courier_cost"])
        if inp.self_ship_courier_cost is None:
            assumptions.append(f"Courier cost ₹{shipping:,.0f} per order (typical; enter your quote)")

    ads = inp.ads_per_order
    if ads is None:
        ads = round(price * 0.10, 2)
        assumptions.append(f"Advertising ₹{ads:,.0f} per order (10% of price, a typical launch figure)")
    ret_each = inp.return_cost_each
    if ret_each is None:
        ret_each = fb.weight_handling + fb.closing + shipping
        assumptions.append("Each return costs the shipping and closing fee again")
    return_allow = inp.return_rate_pct / 100 * ret_each
    damage_allow = inp.damage_rate_pct / 100 * landed

    variable = landed + fees_counted + shipping + ads + return_allow + damage_allow + inp.other_costs
    contribution = price_ex - variable
    margin = contribution / price_ex * 100 if price_ex else 0.0

    sourcing_pct = inp.purchase_cost / price if price else 0
    if not SOURCING_BAND[0] <= sourcing_pct <= SOURCING_BAND[1]:
        warnings.append(f"Purchase cost is {sourcing_pct:.0%} of the price; the brief's beginner band is 20-35%")
    if 900 <= price < 1000 and float(schedule["referral"].get("zero_below_price") or 0) == 1000:
        warnings.append("Price is just under ₹1,000: going to ₹1,000 or more adds the full referral fee on the whole price")
    if schedule.get("status") != "verified":
        warnings.append("Amazon fees are ESTIMATES until you check them in Seller Central and mark the fee schedule verified")

    units = max(inp.monthly_units, 0)
    inventory = inp.order_quantity * (inp.purchase_cost + purchase_gst + inp.inbound_transport + inp.packaging + inp.labelling)
    working_capital = inventory + inp.launch_costs + ads * units + inp.fixed_monthly_costs
    landed_unit = landed if landed else None
    contrib_pos = contribution > 0

    be_price = None
    if with_break_even:
        be_price = break_even_price(inp, schedule)

    return ProfitResult(
        channel=inp.channel, channel_label=CHANNEL_LABELS[inp.channel],
        selling_price=_r(price), price_ex_gst=_r(price_ex), output_gst=_r(out_gst),
        purchase_cost=_r(inp.purchase_cost), purchase_gst=_r(purchase_gst), landed_cost=_r(landed),
        fees={**asdict(fb), "total_incl_gst": fb.total_incl_gst, "gst_recoverable": inp.itc_claimable},
        amazon_fees=_r(fees_counted), shipping_cost=_r(shipping), ads_per_order=_r(ads),
        return_allowance=_r(return_allow), damage_allowance=_r(damage_allow), other_costs=_r(inp.other_costs),
        variable_cost=_r(variable), contribution=_r(contribution), contribution_before_ads=_r(contribution + ads),
        margin_pct=round(margin, 1), meets_target=margin >= inp.target_margin_pct,
        monthly_units=units, monthly_revenue=_r(price * units), monthly_contribution=_r(contribution * units),
        break_even_price=be_price,
        break_even_units=math.ceil(inp.launch_costs / contribution) if contrib_pos else None,
        monthly_break_even_units=math.ceil(inp.fixed_monthly_costs / contribution) if contrib_pos else None,
        inventory_investment=_r(inventory), working_capital=_r(working_capital),
        fits_budget=None if inp.budget is None else working_capital <= inp.budget,
        return_on_inventory_pct=round(contribution / landed_unit * 100, 1) if landed_unit else None,
        monthly_return_on_inventory_pct=round(contribution * units / inventory * 100, 1) if inventory else None,
        months_of_stock=round(inp.order_quantity / units, 1) if units else None,
        break_even_acos_pct=round((contribution + ads) / price * 100, 1) if price else None,
        cash_held_per_unit=_r(price_ex * float(schedule["tcs_pct"]) / 100 + price * float(schedule["tds_pct"]) / 100),
        sourcing_pct=round(sourcing_pct * 100, 1), warnings=warnings, assumptions=assumptions,
    )


def break_even_price(inp: ProfitInputs, schedule: dict) -> float | None:
    """Lowest selling price (whole rupees) at which contribution is zero or more, other inputs unchanged.
    Scans rupee by rupee because fees jump at price bands (e.g. referral at ₹1,000)."""
    top = int(max(inp.selling_price * 3, 2000))
    for p in range(1, top + 1):
        r = calculate(replace(inp, selling_price=float(p)), schedule, with_break_even=False)
        if r.contribution >= 0:
            return float(p)
    return None


SCENARIOS = [
    {"key": "conservative", "label": "Conservative",
     "description": "Price 5% lower, stock 10% dearer, 40% fewer sales, 50% more ad spend and returns, shipping to far zones",
     "price": 0.95, "purchase": 1.10, "units": 0.6, "ads": 1.5, "returns": 1.5, "zone": "national"},
    {"key": "expected", "label": "Expected", "description": "Your figures as entered",
     "price": 1.0, "purchase": 1.0, "units": 1.0, "ads": 1.0, "returns": 1.0, "zone": None},
    {"key": "optimistic", "label": "Optimistic",
     "description": "Stock 5% cheaper, 30% more sales, 30% less ad spend and fewer returns, more local orders",
     "price": 1.0, "purchase": 0.95, "units": 1.3, "ads": 0.7, "returns": 0.7, "zone": "local"},
]


def scenario_inputs(inp: ProfitInputs, sc: dict) -> ProfitInputs:
    ads = inp.ads_per_order if inp.ads_per_order is not None else round(inp.selling_price * 0.10, 2)
    return replace(
        inp,
        selling_price=round(inp.selling_price * sc["price"], 2),
        purchase_cost=round(inp.purchase_cost * sc["purchase"], 2),
        monthly_units=round(inp.monthly_units * sc["units"], 1),
        ads_per_order=round(ads * sc["ads"], 2),
        return_rate_pct=round(inp.return_rate_pct * sc["returns"], 2),
        zone=sc["zone"] or inp.zone,
    )


def full_analysis(inp: ProfitInputs, schedule: dict) -> dict:
    """Result for the chosen channel, the same inputs on every channel, and the three scenarios."""
    main = calculate(inp, schedule)
    channels = [asdict(main) if c == inp.channel else asdict(calculate(replace(inp, channel=c), schedule)) for c in CHANNELS]
    best = max(channels, key=lambda c: c["contribution"])
    scenarios = []
    for sc in SCENARIOS:
        r = calculate(scenario_inputs(inp, sc), schedule, with_break_even=sc["key"] != "expected")
        if sc["key"] == "expected":
            r = main
        scenarios.append({"key": sc["key"], "label": sc["label"], "description": sc["description"], "result": asdict(r)})
    return {
        "inputs": asdict(inp),
        "result": asdict(main),
        "channels": channels,
        "best_channel": best["channel"],
        "scenarios": scenarios,
        "fees_status": schedule.get("status", "estimate"),
        "fee_schedule_name": schedule.get("name"),
        "disclaimer": "Contribution is not taxable profit. Fees are "
                      + ("verified by you" if schedule.get("status") == "verified" else "estimates")
                      + ". Confirm GST and tax settings with a chartered accountant.",
    }


def quick_margin(price: float, category: str | None, weight: float | None, schedule: dict,
                 sourcing_share: float = 0.30, target: float = 20.0) -> ProfitResult:
    """Margin estimate used by the score when the user has not entered real costs yet:
    purchase cost assumed at 30% of price (middle of the brief's 20-35% band), Easy Ship, regional, defaults."""
    inp = ProfitInputs(selling_price=price, purchase_cost=round(price * sourcing_share, 2), category=category,
                       weight_grams=weight, target_margin_pct=target)
    return calculate(inp, schedule, with_break_even=False)
