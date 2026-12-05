"""Simulated demo data.

Used when no live data provider is configured, so the app can be explored end to end.
Every record is marked `is_simulated=True`, uses a `DEMO` ASIN prefix, and the UI labels it as
simulated. None of these numbers describe real Amazon listings.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.integrations.base import CategoryRecord, DiscoveryRequest, DiscoveryResult, HistoryPoint, ProductRecord

# (category, subcategory, title, base price INR, weight g)
CATALOGUE: list[tuple[str, str, str, int, int]] = [
    ("Home & Kitchen", "Kitchen Storage", "Stainless Steel Spice Rack, 3 Tier", 649, 900),
    ("Home & Kitchen", "Kitchen Tools", "Silicone Spatula Set of 4", 349, 250),
    ("Home & Kitchen", "Kitchen Tools", "Vegetable Chopper with Container", 449, 600),
    ("Home & Kitchen", "Dining", "Glass Water Bottle Set of 6", 799, 2400),
    ("Home & Kitchen", "Kitchen Linen", "Cotton Kitchen Towels, Pack of 6", 399, 350),
    ("Home & Kitchen", "Small Appliances", "Electric Milk Frother, Rechargeable USB", 899, 300),
    ("Home & Kitchen", "Kitchen Storage", "Airtight Pantry Containers, Set of 5", 699, 1100),
    ("Home Organization", "Wardrobe", "Foldable Wardrobe Organiser, 6 Compartments", 499, 450),
    ("Home Organization", "Bathroom", "Wall-Mounted Bathroom Shelf, No Drilling", 549, 500),
    ("Home Organization", "Drawers", "Drawer Divider Organiser, Set of 8", 399, 300),
    ("Home Organization", "Shoe Storage", "Over-Door Shoe Organiser, 24 Pockets", 449, 400),
    ("Home Organization", "Cable Management", "Cable Organiser Box with Lid", 599, 700),
    ("Home Organization", "Wardrobe", "Velvet Hangers, Pack of 20", 699, 1400),
    ("Travel Accessories", "Packing", "Packing Cubes Set of 6", 599, 500),
    ("Travel Accessories", "Toiletry", "Hanging Toiletry Bag, Waterproof", 449, 300),
    ("Travel Accessories", "Comfort", "Memory Foam Neck Pillow", 499, 350),
    ("Travel Accessories", "Documents", "Passport Holder with RFID Blocking", 299, 100),
    ("Travel Accessories", "Luggage", "Luggage Tags, Set of 4", 249, 80),
    ("Travel Accessories", "Electronics", "Universal Travel Adapter with USB", 799, 200),
    ("Pet Supplies", "Grooming", "Pet Grooming Glove", 299, 120),
    ("Pet Supplies", "Feeding", "Stainless Steel Double Pet Bowl", 449, 600),
    ("Pet Supplies", "Toys", "Rope Chew Toy Set for Dogs, 5 Pieces", 399, 400),
    ("Pet Supplies", "Beds", "Washable Pet Bed, Medium", 999, 1500),
    ("Pet Supplies", "Walking", "Reflective Dog Leash, 1.5 m", 349, 200),
    ("Pet Supplies", "Health", "Pet Multivitamin Chews, 60 Count", 599, 250),
    ("Office & Stationery", "Desk Organisers", "Bamboo Desk Organiser with Drawer", 699, 800),
    ("Office & Stationery", "Notebooks", "A5 Dotted Journal, Hardbound", 349, 350),
    ("Office & Stationery", "Writing", "Gel Pen Set, 24 Colours", 299, 200),
    ("Office & Stationery", "Desk Accessories", "Laptop Stand, Adjustable Aluminium", 1299, 1300),
    ("Office & Stationery", "Filing", "Expanding File Folder, 13 Pockets", 399, 400),
    ("Office & Stationery", "Desk Accessories", "Large Desk Mat, PU Leather", 549, 450),
    ("Sports & Fitness", "Yoga", "Yoga Mat 6 mm with Carry Strap", 699, 1000),
    ("Sports & Fitness", "Strength", "Resistance Bands Set of 5", 449, 300),
    ("Sports & Fitness", "Cardio", "Adjustable Skipping Rope with Counter", 349, 250),
    ("Sports & Fitness", "Recovery", "Foam Roller, 33 cm", 599, 500),
    ("Sports & Fitness", "Hydration", "Motivational Water Bottle, 2 L", 499, 450),
    ("Sports & Fitness", "Strength", "Hand Grip Strengthener, Adjustable", 299, 150),
    ("Car Accessories", "Interior", "Car Seat Gap Filler, Pair", 399, 250),
    ("Car Accessories", "Cleaning", "Microfibre Cleaning Cloths, Pack of 8", 449, 400),
    ("Car Accessories", "Interior", "Car Back Seat Organiser with Tablet Holder", 599, 700),
    ("Car Accessories", "Mounts", "Dashboard Phone Holder", 499, 200),
    ("Car Accessories", "Electronics", "Car Charger Dual USB Fast Charging", 549, 80),
    ("Car Accessories", "Fragrance", "Car Air Freshener Gel, Pack of 3", 299, 300),
    ("Lifestyle", "Bags", "Canvas Tote Bag with Zip", 399, 300),
    ("Lifestyle", "Accessories", "Minimalist Slim Wallet", 449, 100),
    ("Lifestyle", "Home Decor", "Ceramic Planter Set of 3", 849, 2000),
    ("Lifestyle", "Wellness", "Acupressure Mat and Pillow Set", 899, 900),
    ("Lifestyle", "Festive", "Diwali Decorative Lights String, 10 m", 399, 300),
    ("Lifestyle", "Accessories", "Reusable Shopping Bags, Pack of 5", 299, 250),
]

HISTORY_DAYS = 120
# Invented brand names so brand-concentration analysis has something to work with
DEMO_BRANDS = ["Kaveri Home", "UrbanNest", "Trailmate", "Pawsome", "DeskCraft", "FitArc", "AutoEase", "Leela Living"]


def _record(i: int, row: tuple[str, str, str, int, int], now: datetime) -> ProductRecord:
    category, subcategory, title, base_price, weight = row
    rng = random.Random(1000 + i)  # deterministic per product
    asin = f"DEMO{i:06d}"

    base_rank = rng.choice([800, 2500, 6000, 15000, 40000, 90000])
    trend = rng.choice([-0.45, -0.25, -0.1, 0.0, 0.15, 0.4])  # negative = rank improving (lower)
    reviews = rng.choice([40, 150, 600, 2200, 7500, 18000])
    rating = Decimal(str(round(rng.uniform(3.4, 4.6), 1)))
    offers = rng.choice([1, 2, 4, 8, 15, 30])

    history: list[HistoryPoint] = []
    for d in range(HISTORY_DAYS, -1, -3):
        progress = 1 - d / HISTORY_DAYS
        rank = int(base_rank * (1 + trend * progress) * rng.uniform(0.85, 1.15))
        price = Decimal(base_price) * Decimal(str(round(rng.uniform(0.92, 1.06), 2)))
        rev = int(reviews * (0.75 + 0.25 * progress))
        history.append(
            HistoryPoint(
                observed_at=(now - timedelta(days=d)).replace(hour=6, minute=0, second=0, microsecond=0),
                price=price.quantize(Decimal("1")),
                sales_rank=max(1, rank),
                review_count=rev,
                rating=rating,
                offer_count=offers,
            )
        )

    last, prev = history[-1], history[-2]
    return ProductRecord(
        asin=asin,
        title=f"{title} (simulated)",
        url=None,  # no real listing exists
        category=category,
        subcategory=subcategory,
        image_url=None,
        brand=rng.choice(DEMO_BRANDS[:4] if i % 3 else DEMO_BRANDS),
        listed_since=now - timedelta(days=rng.choice([45, 120, 400, 900, 1600])),
        current_price=last.price,
        previous_price=prev.price,
        sales_rank=last.sales_rank,
        previous_sales_rank=prev.sales_rank,
        review_count=last.review_count,
        rating=rating,
        offer_count=offers,
        estimated_monthly_demand=None,  # never invented, even in demo mode
        category_external_id=f"demo:{category}/{subcategory}",
        weight_grams=weight,
        length_cm=Decimal(rng.choice([12, 18, 25, 32, 45])),
        width_cm=Decimal(rng.choice([8, 12, 18, 24])),
        height_cm=Decimal(rng.choice([3, 6, 10, 15])),
        data_confidence="low",
        is_simulated=True,
        history=history,
    )


def demo_category_id(category: str, subcategory: str | None = None) -> str:
    return f"demo:{category}/{subcategory}" if subcategory else f"demo:{category}"


def _matches_finder(r: ProductRecord, request: DiscoveryRequest) -> bool:
    f = request.finder
    checks = [
        (f.min_price, lambda: r.current_price is not None and r.current_price >= f.min_price),
        (f.max_price, lambda: r.current_price is not None and r.current_price <= f.max_price),
        (f.max_sales_rank, lambda: r.sales_rank is not None and r.sales_rank <= f.max_sales_rank),
        (f.min_reviews, lambda: r.review_count is not None and r.review_count >= f.min_reviews),
        (f.max_reviews, lambda: r.review_count is not None and r.review_count <= f.max_reviews),
        (f.min_rating, lambda: r.rating is not None and r.rating >= f.min_rating),
        (f.max_offers, lambda: r.offer_count is not None and r.offer_count <= f.max_offers),
        (f.max_weight_grams, lambda: r.weight_grams is not None and r.weight_grams <= f.max_weight_grams),
    ]
    return all(test() for limit, test in checks if limit is not None)


class DemoProvider:
    name = "demo"
    label = "Simulated demo data"

    def is_configured(self) -> bool:
        return True

    def _all(self) -> list[ProductRecord]:
        now = datetime.now(timezone.utc)
        return [_record(i, row, now) for i, row in enumerate(CATALOGUE, start=1)]

    def discover(self, request: DiscoveryRequest) -> DiscoveryResult:
        records = self._all()
        if request.category_ids:
            ids = set(request.category_ids)
            records = [
                r for r in records
                if r.category_external_id in ids or demo_category_id(r.category or "") in ids
            ]
        elif request.categories:
            records = [r for r in records if r.category in request.categories]
        if request.keyword:
            kw = request.keyword.lower()
            records = [r for r in records if kw in r.title.lower()]
        if request.mode == "finder":
            records = [r for r in records if _matches_finder(r, request)]
            records.sort(key=lambda r: r.sales_rank or 10**9)
        return DiscoveryResult(records=records[: request.max_products], notes=["All records are simulated."])

    def refresh(self, asins: list[str]) -> DiscoveryResult:
        """A new simulated observation 'now' for each product, drifting from its generated latest values."""
        wanted = set(asins)
        rng = random.Random()
        out = []
        for r in self._all():
            if r.asin not in wanted:
                continue
            r.history = []  # the service stores the current values as one new observation
            r.sales_rank = max(1, int((r.sales_rank or 1000) * rng.uniform(0.8, 1.2)))
            r.current_price = (Decimal(r.current_price or 0) * Decimal(str(round(rng.uniform(0.95, 1.05), 2)))).quantize(Decimal("1"))
            r.review_count = (r.review_count or 0) + rng.randint(0, 25)
            out.append(r)
        return DiscoveryResult(records=out, notes=[f"Refreshed {len(out)} simulated products"])

    def categories(self, parent_id: str | None) -> list[CategoryRecord]:
        if parent_id is None:
            names = sorted({row[0] for row in CATALOGUE})
            return [CategoryRecord(demo_category_id(n), n, None, True, sum(1 for r in CATALOGUE if r[0] == n), True) for n in names]
        parent_name = parent_id.removeprefix("demo:")
        subs = sorted({row[1] for row in CATALOGUE if row[0] == parent_name})
        return [
            CategoryRecord(demo_category_id(parent_name, sub), sub, parent_id, False,
                           sum(1 for r in CATALOGUE if r[0] == parent_name and r[1] == sub), True)
            for sub in subs
        ]
