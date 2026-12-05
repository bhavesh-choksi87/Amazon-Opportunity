"""A Keepa /product response shaped like the documented format (values invented for tests)."""

# Keepa minutes for 2026-11-01 00:00 UTC and later observations
from datetime import datetime, timezone  # noqa: E402


def km(dt: datetime) -> int:
    return int(dt.timestamp() // 60) - 21_564_000


t1 = km(datetime(2026, 11, 1, tzinfo=timezone.utc))
t2 = km(datetime(2026, 11, 15, tzinfo=timezone.utc))
t3 = km(datetime(2026, 12, 1, tzinfo=timezone.utc))


def keepa_product(asin="B0TEST0001", title="Steel Kitchen Organiser Rack", monthly_sold=300):
    csv = [None] * 19
    csv[0] = [t1, -1, t3, -1]  # Amazon not selling
    csv[1] = [t1, 59900, t2, 54900, t3, 49900]  # lowest new price in paise
    csv[3] = [t1, 9000, t2, 7000, t3, 4000]  # sales rank improving
    csv[11] = [t1, 3, t3, 5]
    csv[16] = [t1, 42, t3, 43]  # 4.2 -> 4.3 stars
    csv[17] = [t1, 120, t2, 150, t3, 210]
    csv[18] = [t1, 59900, 0, t3, 49900, 0]  # buy box: time, price, shipping
    return {
        "asin": asin,
        "title": title,
        "brand": "TestBrand",
        "imagesCSV": "abc123.jpg,def.jpg",
        "categoryTree": [{"catId": 976442031, "name": "Home & Kitchen"}, {"catId": 1, "name": "Kitchen Storage"}],
        "packageWeight": 650,
        "packageLength": 300,
        "packageWidth": 120,
        "packageHeight": 80,
        "monthlySold": monthly_sold,
        "csv": csv,
    }
