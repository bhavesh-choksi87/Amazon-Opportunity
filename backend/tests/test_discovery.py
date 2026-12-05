from decimal import Decimal

from sqlalchemy import func, select

from app.integrations.base import DiscoveryRequest, ProductRecord
from app.integrations.file_import import parse_file
from app.integrations.keepa import parse_product
from app.models import DiscoveryRun, Product, ProductSnapshot
from app.services.discovery import ingest_records, run_discovery
from app.services.screening import ScreeningFilters, compute_flags, passes
from tests.fixtures import keepa_product


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_demo_discovery_is_labelled_simulated(db):
    run = run_discovery(db, "demo", DiscoveryRequest(max_products=500))
    assert run.status == "succeeded" and run.products_new > 40
    products = list(db.scalars(select(Product)))
    assert all(p.is_simulated and p.asin.startswith("DEMO") and "(simulated)" in p.title for p in products)
    assert all(p.estimated_monthly_demand is None for p in products)


def test_rerun_does_not_duplicate(db):
    run_discovery(db, "demo", DiscoveryRequest(max_products=500))
    n_products, n_snaps = count(db, Product), count(db, ProductSnapshot)
    run2 = run_discovery(db, "demo", DiscoveryRequest(max_products=500))
    assert run2.products_new == 0 and run2.products_updated == n_products
    assert count(db, Product) == n_products
    assert count(db, ProductSnapshot) == n_snaps  # same timestamps are not stored twice


def test_duplicates_within_batch_are_ignored(db):
    rec = ProductRecord(asin="B0DUP", title="Thing", current_price=Decimal("399"))
    run = ingest_records(db, [rec, rec], "csv_import")
    assert run.products_seen == 1 and count(db, Product) == 1


def test_keepa_record_history_stored(db):
    ingest_records(db, [parse_product(keepa_product(), "Home & Kitchen")], "keepa")
    p = db.scalar(select(Product))
    assert len(p.snapshots) == 3
    assert [s.sales_rank for s in p.snapshots] == [9000, 7000, 4000]
    assert p.passes_filters is True and p.risk_flags == ["insufficient_history"]


def test_update_does_not_erase_known_values(db):
    ingest_records(db, [ProductRecord(asin="B0X", title="Mat", weight_grams=500, current_price=Decimal("499"))], "csv_import")
    ingest_records(db, [ProductRecord(asin="B0X", title="Mat", current_price=Decimal("479"))], "csv_import")
    p = db.scalar(select(Product))
    assert p.weight_grams == 500 and p.current_price == Decimal("479.00")


def test_failed_provider_records_failed_run(db):
    run = run_discovery(db, "keepa", DiscoveryRequest())
    assert run.status == "failed" and "KEEPA_API_KEY" in run.error
    assert count(db, DiscoveryRun) == 1


def test_flags():
    f = ScreeningFilters()
    flags = compute_flags("Glass Bottle Rechargeable USB", None, Decimal("1500"), 2000, (Decimal(60), None, None), 40, 20000, Decimal("3.2"), 2, f)
    assert {"fragile", "electronic", "price_out_of_range", "heavy", "oversize", "high_competition", "low_rating", "insufficient_history"} <= set(flags)
    assert not passes(flags, f)
    ok = compute_flags("Cotton Tote Bag", "Lifestyle", Decimal("399"), 300, (Decimal(30), Decimal(20), Decimal(2)), 3, 200, Decimal("4.3"), 30, f)
    assert ok == [] and passes(ok, f)
    assert "missing_price" in compute_flags("X", None, None, None, (None, None, None), None, None, None, 10, f)


def test_csv_import_parsing():
    content = "ASIN,Product Name,Price,BSR,Reviews,Rating,Category\nb0abc,Pet Bowl,\"₹ 1,049\",1200,85,4.4,Pet Supplies\n,No asin,1,1,1,1,x\n".encode()
    records, warnings = parse_file("research.csv", content)
    assert len(records) == 1 and len(warnings) == 1
    r = records[0]
    assert r.asin == "B0ABC" and r.current_price == Decimal("1049.00") and r.sales_rank == 1200 and r.data_confidence == "medium"


def test_xlsx_import_parsing():
    import io

    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append(["asin", "title", "price"])
    wb.active.append(["B0XL", "Yoga Mat", 699])
    buf = io.BytesIO()
    wb.save(buf)
    records, _ = parse_file("x.xlsx", buf.getvalue())
    assert records[0].current_price == Decimal("699.00")
