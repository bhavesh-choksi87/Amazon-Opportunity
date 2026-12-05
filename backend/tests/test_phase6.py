"""Phase 6: supplier database, quotes and comparison, verification workflow, web search and CSV import."""
from decimal import Decimal

import httpx
import respx

from app.core.config import get_settings
from app.integrations import supplier_search
from app.models import Product, Supplier
from app.services.suppliers import check_gstin, seed_demo_suppliers

GSTIN = "27AAPFU0939F1ZV"  # a publicly cited example with a valid check digit


def make_product(db, asin="B0SUPTEST1", price="499", simulated=False, category="Home & Kitchen") -> int:
    p = Product(asin=asin, title="Steel Drawer Organiser", category=category, current_price=Decimal(price),
                weight_grams=400, data_source="demo" if simulated else "keepa", is_simulated=simulated)
    db.add(p)
    db.commit()
    return p.id


def supplier_component(client, pid):
    a = client.get(f"/api/products/{pid}/analysis").json()
    return next(c for c in a["score"]["components"] if c["key"] == "supplier"), a["score"]


def tick_all_required(client, sid):
    steps = client.get("/api/suppliers/meta").json()["steps"]
    r = None
    for st in steps:
        if st["required"]:
            r = client.post(f"/api/suppliers/{sid}/verification", json={"step": st["key"], "done": True, "note": "ok"})
            assert r.status_code == 200, r.text
    return r.json()


def test_gstin_check():
    ok = check_gstin(GSTIN)
    assert ok["valid_format"] and ok["state"] == "Maharashtra" and ok["pan"] == "AAPFU0939F"
    assert not check_gstin("27AAPFU0939F1ZX")["valid_format"]  # wrong check digit
    assert not check_gstin("12345")["valid_format"]
    assert check_gstin(None) is None


def test_supplier_crud_and_lead_status(client):
    r = client.post("/api/suppliers", json={"name": "Shree Steelware", "city": "Mumbai", "website": "shreesteel.example.in",
                                            "categories": ["Home & Kitchen", " "], "gstin": GSTIN.lower()})
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["status"] == "lead" and s["website"] == "https://shreesteel.example.in" and s["categories"] == ["Home & Kitchen"]
    assert s["gstin"] == GSTIN and s["gstin_check"]["valid_format"]
    lst = client.get("/api/suppliers?city=mumbai").json()
    assert [x["id"] for x in lst["items"]] == [s["id"]] and lst["counts"] == {"lead": 1}
    assert client.get("/api/suppliers?category=home %26 kitchen").json()["items"]
    # "verified" cannot be set directly
    assert client.patch(f"/api/suppliers/{s['id']}", json={"status": "verified"}).status_code == 422
    r = client.patch(f"/api/suppliers/{s['id']}", json={"status": "contacted", "quality_rating": 4})
    assert r.json()["status"] == "contacted" and r.json()["last_contacted_at"] and r.json()["quality_rating"] == 4
    assert client.patch(f"/api/suppliers/{s['id']}", json={"status": "rejected"}).json()["status"] == "rejected"
    assert client.delete(f"/api/suppliers/{s['id']}").status_code == 200
    assert client.get(f"/api/suppliers/{s['id']}").status_code == 404


def test_verification_workflow_and_score(client, db):
    pid = make_product(db)
    s = client.post("/api/suppliers", json={"name": "Patel Plastics", "city": "Ahmedabad"}).json()
    # GSTIN step needs a valid GSTIN first
    r = client.post(f"/api/suppliers/{s['id']}/verification", json={"step": "gstin_checked", "done": True})
    assert r.status_code == 422
    assert client.post(f"/api/suppliers/{s['id']}/verification", json={"step": "nope", "done": True}).status_code == 422
    client.patch(f"/api/suppliers/{s['id']}", json={"gstin": GSTIN})

    # An unverified quote: still provisional, capped at 3, "Unverified supplier" stays
    q = client.post(f"/api/suppliers/{s['id']}/quotes", json={"product_id": pid, "unit_price": 120, "moq": 200,
                                                              "lead_time_days": 10, "freight_per_unit": 5}).json()
    comp, score = supplier_component(client, pid)
    assert comp["points"] == 3 and comp["provisional"] and "Unverified supplier" in score["risk_flags"]

    one = client.post(f"/api/suppliers/{s['id']}/verification", json={"step": "spoke_directly", "done": True}).json()
    assert one["status"] == "contacted" and "sample_received" in one["verification_missing"]
    done = tick_all_required(client, s["id"])
    assert done["status"] == "verified" and done["verified_at"] and done["gst_invoice"] is True
    assert done["verification_missing"] == []
    comp, score = supplier_component(client, pid)
    assert comp["points"] == 5 and not comp["provisional"] and "Unverified supplier" not in score["risk_flags"]
    assert score["version"] == "v3"

    # Unticking a required step drops it back out of "verified"
    back = client.post(f"/api/suppliers/{s['id']}/verification", json={"step": "sample_received", "done": False}).json()
    assert back["status"] == "contacted" and back["verified_at"] is None
    # Changing the GSTIN un-ticks the GSTIN check
    tick_all_required(client, s["id"])
    after = client.patch(f"/api/suppliers/{s['id']}", json={"gstin": "29AAGCB7383J1Z4"}).json()
    assert after["status"] != "verified" and "gstin_checked" in after["verification_missing"]

    assert client.delete(f"/api/supplier-quotes/{q['id']}").status_code == 200


def test_quote_comparison_and_use_in_profit(client, db):
    pid = make_product(db, price="599")
    a = client.post("/api/suppliers", json={"name": "A", "gst_invoice": True, "custom_packaging": True,
                                            "quality_rating": 5, "communication_rating": 4, "reliability_rating": 4}).json()
    b = client.post("/api/suppliers", json={"name": "B", "gst_invoice": False}).json()
    client.post(f"/api/suppliers/{a['id']}/quotes", json={"product_id": pid, "unit_price": 150, "moq": 300, "lead_time_days": 7,
                                                          "freight_per_unit": 6, "gst_pct": 18})
    client.post(f"/api/suppliers/{b['id']}/quotes", json={"product_id": pid, "unit_price": 120, "moq": 2000, "lead_time_days": 30})
    assert client.post(f"/api/suppliers/{a['id']}/quotes", json={"unit_price": 10}).status_code == 422  # no product, no description

    c = client.get(f"/api/products/{pid}/supplier-quotes").json()
    rows = {r["supplier_name"]: r for r in c["quotes"]}
    assert rows["A"]["landed_unit"] == 156 and rows["A"]["landed_unit_incl_gst"] == 183
    assert rows["A"]["moq_cash"] == 300 * 183 and rows["A"]["sourcing_pct"] == round(100 * 156 / 599, 1)
    assert rows["B"]["criteria"]["price"] == 10 and rows["A"]["criteria"]["price"] < 10
    assert rows["B"]["criteria"]["invoice"] == 0 and rows["A"]["criteria"]["invoice"] == 10
    assert rows["B"]["criteria"]["quality"] is None  # unknown is not guessed
    assert rows["A"]["criteria"]["packaging"] == 7 and rows["A"]["criteria_known"] == 8
    assert any("GST invoice" in w for w in rows["B"]["warnings"]) and any("budget" in w for w in rows["B"]["warnings"])
    assert all("not verified" in w for r in rows.values() for w in r["warnings"][:1])
    assert rows["A"]["margin"]["margin_pct"] is not None and c["recommendation"].startswith("A ")

    qa = rows["A"]["quote_id"]
    r = client.post(f"/api/supplier-quotes/{qa}/use-in-profit", json={})
    assert r.status_code == 200, r.text
    saved = r.json()["saved"]
    assert saved["inputs"]["purchase_cost"] == 150 and saved["inputs"]["inbound_transport"] == 6
    assert saved["inputs"]["order_quantity"] >= 300 and saved["name"].startswith("Quote: A")
    # B gives no GST invoice, so input tax credit cannot be claimed
    rb = client.post(f"/api/supplier-quotes/{rows['B']['quote_id']}/use-in-profit", json={}).json()
    assert rb["saved"]["inputs"]["itc_claimable"] is False


def test_csv_import(client, db):
    make_product(db, asin="B0IMPORT01")
    csv = ("Supplier Name,City,Category,Phone,GSTIN,GST Invoice,Unit Price,MOQ,ASIN,Verified\n"
           "Mumbai Moulders,Mumbai,Home & Kitchen,+91 98200 00000,27AAPFU0939F1ZV,yes,95,500,B0IMPORT01,yes\n"
           "Rajkot Metal,Rajkot,Home & Kitchen,,,no,abc,,,\n"
           ",Pune,,,,,,,,\n"
           "Mumbai Moulders,Mumbai,,,,,99,400,B0UNKNOWN9,\n")
    r = client.post("/api/suppliers/import", files={"file": ("suppliers.csv", csv.encode(), "text/csv")})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["created"] == 2 and out["updated"] == 1 and out["quotes"] == 2
    w = " ".join(out["warnings"])
    assert "verification/status column was ignored" in w and "not a number" in w and "no supplier name" in w and "B0UNKNOWN9" in w
    items = client.get("/api/suppliers").json()["items"]
    assert {s["status"] for s in items} == {"lead"}  # never imported as verified
    mm = next(s for s in items if s["name"] == "Mumbai Moulders")
    assert mm["phone"] == "+91 98200 00000" and mm["contact_source"] == "Your file suppliers.csv" and mm["gst_invoice"] is True
    assert client.post("/api/suppliers/import", files={"file": ("x.csv", b"foo,bar\n1,2\n", "text/csv")}).status_code == 422


def test_search_without_key_gives_directory_links_only(client):
    r = client.get("/api/suppliers/search", params={"q": "steel drawer organiser", "city": "Mumbai"}).json()
    assert r["configured"] is False and r["results"] == []
    assert any(link["name"] == "IndiaMART" and "steel+drawer+organiser+Mumbai" in link["url"] for link in r["links"])


@respx.mock
def test_brave_search(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "brave_search_api_key", "test-key")
    route = respx.get(supplier_search.ENDPOINT).mock(return_value=httpx.Response(200, json={"web": {"results": [
        {"title": "Steel organiser manufacturer, Mumbai", "url": "https://www.indiamart.com/shree-steel/", "description": "Maker"},
        {"title": "bad", "url": "javascript:alert(1)"},
    ]}}))
    r = client.get("/api/suppliers/search", params={"q": "steel organiser", "city": "Mumbai", "directory": "indiamart"}).json()
    sent = route.calls.last.request
    assert sent.headers["X-Subscription-Token"] == "test-key" and "site%3Aindiamart.com" in str(sent.url)
    assert len(r["results"]) == 1 and r["results"][0]["site"] == "indiamart.com" and r["results"][0]["saved_supplier_id"] is None
    # Save a result as a lead, then it shows as saved, and saving twice is refused
    s = client.post("/api/suppliers", json={"name": "Shree Steel", "source": "web_search",
                                            "source_url": "https://www.indiamart.com/shree-steel/"}).json()
    r2 = client.get("/api/suppliers/search", params={"q": "steel organiser"}).json()
    assert r2["results"][0]["saved_supplier_id"] == s["id"]
    assert client.post("/api/suppliers", json={"name": "x", "source_url": "https://www.indiamart.com/shree-steel/"}).status_code == 409

    respx.get(supplier_search.ENDPOINT).mock(return_value=httpx.Response(429))
    r3 = client.get("/api/suppliers/search", params={"q": "steel organiser"}).json()
    assert r3["results"] == [] and "rate limit" in r3["error"]


def test_demo_suppliers_are_simulated_and_only_count_for_demo_products(client, db):
    demo = make_product(db, asin="B0DEMO0001", simulated=True)
    real = make_product(db, asin="B0REAL0001")
    assert seed_demo_suppliers(db) == 3
    assert seed_demo_suppliers(db) == 0  # only once
    sups = list(db.query(Supplier))
    assert all(s.is_simulated and s.status == "lead" and not s.phone and not s.email for s in sups)
    from app.services.scoring import recalculate_all

    recalculate_all(db)
    assert supplier_component(client, demo)[0]["explanation"].startswith("PROVISIONAL: a quote from a supplier")
    assert "No suppliers saved" in supplier_component(client, real)[0]["explanation"]
    # demo suppliers cannot be verified
    r = client.post(f"/api/suppliers/{sups[0].id}/verification", json={"step": "spoke_directly", "done": True})
    assert r.status_code == 422
    c = client.get(f"/api/products/{demo}/supplier-quotes").json()
    assert len(c["quotes"]) == 3 and all(q["is_simulated"] for q in c["quotes"])
    for s in sups:  # deleting the demo suppliers keeps them gone
        assert client.delete(f"/api/suppliers/{s.id}").status_code == 200
    assert seed_demo_suppliers(db) == 0
