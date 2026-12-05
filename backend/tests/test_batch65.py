"""Batch 65: Open and Edit on saved documents, with item details on lists. Drafts are editable; posted documents change only their non-financial fields."""
from decimal import Decimal as D

from apps.core.models import Role
from conftest import client_for, make_user


def mk_po(api, qty=50, price="20"):
    s = api.post("/api/v1/procurement/suppliers/", {"name": "Bole Supplies"}, format="json")
    it = api.post("/api/v1/procurement/items/", {"code": "CEM", "name": "Cement", "uom": "bag"}, format="json")
    assert s.status_code == 201 and it.status_code == 201, (s.data, it.data)
    po = api.post("/api/v1/procurement/orders/", {"supplier": s.data["id"], "date": "2026-03-01",
                  "lines": [{"item": it.data["id"], "qty": qty, "unit_price": price}]}, format="json")
    assert po.status_code == 201, po.data
    return s.data, it.data, po.data


def test_po_list_shows_items_and_line_details(api):
    s, it, po = mk_po(api)
    row = api.get("/api/v1/procurement/orders/").data["results"][0]
    assert row["items_summary"] == "Cement ×50"
    ln = row["lines"][0]
    assert ln["item_code"] == "CEM" and ln["item_name"] == "Cement" and ln["unit"] == "bag" and ln["line_total"] == "1000.00"


def test_draft_po_can_be_edited_and_approved_po_cannot(api):
    s, it, po = mk_po(api)
    r = api.put(f"/api/v1/procurement/orders/{po['id']}/", {"supplier": s["id"], "date": "2026-03-02", "memo": "changed",
                "lines": [{"item": it["id"], "qty": 10, "unit_price": "30"}]}, format="json")
    assert r.status_code == 200, r.data
    assert r.data["memo"] == "changed" and len(r.data["lines"]) == 1 and r.data["lines"][0]["line_total"] == "300.00"
    assert api.post(f"/api/v1/procurement/orders/{po['id']}/approve/").status_code == 200
    r = api.put(f"/api/v1/procurement/orders/{po['id']}/", {"supplier": s["id"], "date": "2026-03-02",
                "lines": [{"item": it["id"], "qty": 1, "unit_price": "1"}]}, format="json")
    assert r.status_code == 400 and "draft" in str(r.data).lower()


def test_bill_edit_only_reference_due_date_and_note(api):
    s, it, po = mk_po(api)
    api.post(f"/api/v1/procurement/orders/{po['id']}/approve/")
    line = api.get(f"/api/v1/procurement/orders/{po['id']}/").data["lines"][0]["id"]
    assert api.post(f"/api/v1/procurement/orders/{po['id']}/receive/", {"date": "2026-03-02", "lines": [{"line": line, "qty": 50}]}, format="json").status_code == 201   # a bill needs received goods
    b = api.post("/api/v1/procurement/bills/", {"supplier": s["id"], "po": po["id"], "date": "2026-03-03", "due_date": "2026-04-03",
                 "amount": "1000", "supplier_ref": "B-1"}, format="json")
    assert b.status_code == 201, b.data
    r = api.patch(f"/api/v1/procurement/bills/{b.data['id']}/", {"supplier_ref": "B-2", "due_date": "2026-04-10", "memo": "ok", "amount": "5"}, format="json")
    assert r.status_code == 400                                      # amounts cannot be changed on a posted bill
    r = api.patch(f"/api/v1/procurement/bills/{b.data['id']}/", {"supplier_ref": "B-2", "due_date": "2026-04-10", "memo": "ok"}, format="json")
    assert r.status_code == 200, r.data
    got = api.get(f"/api/v1/procurement/bills/{b.data['id']}/").data
    assert got["supplier_ref"] == "B-2" and got["due_date"] == "2026-04-10" and got["memo"] == "ok"
    assert D(str(got["amount"])) == D("1000")            # the amount is never changed here
    assert "Cement" in got["items_summary"] and got["payments"] == []
    assert api.patch(f"/api/v1/procurement/bills/{b.data['id']}/", {"due_date": "2026-02-01"}, format="json").status_code == 400


def test_draft_journal_edit_and_posted_journal_refused(api):
    accts = {a["code"]: a["id"] for a in api.get("/api/v1/accounting/accounts/?page_size=100").data["results"]}
    body = {"date": "2026-03-15", "memo": "Rent", "lines": [{"account": accts["1110"], "debit": "1000.00"}, {"account": accts["4000"], "credit": "1000.00"}]}
    j = api.post("/api/v1/accounting/journals/", body, format="json")
    assert j.status_code == 201
    body["memo"] = "Rent corrected"; body["lines"][0]["debit"] = "1200.00"; body["lines"][1]["credit"] = "1200.00"
    r = api.put(f"/api/v1/accounting/journals/{j.data['id']}/", body, format="json")
    assert r.status_code == 200, r.data
    assert r.data["memo"] == "Rent corrected" and sorted(l["debit"] for l in r.data["lines"]) == ["0.00", "1200.00"]
    assert api.post(f"/api/v1/accounting/journals/{j.data['id']}/post/").status_code == 200
    assert api.put(f"/api/v1/accounting/journals/{j.data['id']}/", body, format="json").status_code == 400


def test_invoice_and_receipt_edit_limits(api, mall, vat):
    t = api.post("/api/v1/leasing/tenants/", {"legal_name": "Selam Shoes", "kind": "private_company", "tin": "0012345678"}, format="json").data
    l = api.post("/api/v1/leasing/leases/", {"tenant": t["id"], "unit": mall.unit.id, "start_date": "2026-01-01", "end_date": "2026-12-31",
                 "rent_commencement_date": "2026-01-01", "monthly_rent": "10000", "service_charge": "500", "escalation_months": 0}, format="json").data
    api.post(f"/api/v1/leasing/tenants/{t['id']}/approve/"); api.post(f"/api/v1/leasing/leases/{l['id']}/activate/")
    api.post("/api/v1/billing/run/", {"as_of": "2026-01-05"}, format="json")
    inv = api.get("/api/v1/billing/invoices/").data["results"][0]
    assert inv["contract_no"] == l["contract_no"] and inv["summary"]
    r = api.patch(f"/api/v1/billing/invoices/{inv['id']}/", {"due_date": "2026-01-20", "memo": "agreed", "total": "1"}, format="json")
    assert r.status_code == 400                                          # amounts cannot be changed on an issued invoice
    r = api.patch(f"/api/v1/billing/invoices/{inv['id']}/", {"due_date": "2026-01-20", "memo": "agreed"}, format="json")
    assert r.status_code == 200, r.data
    got = api.get(f"/api/v1/billing/invoices/{inv['id']}/").data
    assert got["due_date"] == "2026-01-20" and got["memo"] == "agreed" and got["total"] == inv["total"]
    assert api.patch(f"/api/v1/billing/invoices/{inv['id']}/", {"due_date": "2025-12-01"}, format="json").status_code == 400
    p = api.post("/api/v1/billing/payments/", {"tenant": t["id"], "amount": "5000", "method": "telebirr", "reference": "TB1", "date": "2026-01-06"}, format="json")
    assert p.status_code == 201
    api.post("/api/v1/billing/payments/", {"tenant": t["id"], "amount": "100", "method": "telebirr", "reference": "TB9", "date": "2026-01-07"}, format="json")
    r = api.patch(f"/api/v1/billing/payments/{p.data['id']}/", {"reference": "TB2", "memo": "slip", "amount": "9"}, format="json")
    assert r.status_code == 400                                      # amounts cannot be changed on a recorded receipt
    r = api.patch(f"/api/v1/billing/payments/{p.data['id']}/", {"reference": "TB2", "memo": "slip"}, format="json")
    assert r.status_code == 200, r.data
    got = api.get(f"/api/v1/billing/payments/{p.data['id']}/").data
    assert got["reference"] == "TB2" and got["memo"] == "slip" and got["amount"] == "5000.00" and got["applied_to"]
    assert api.patch(f"/api/v1/billing/payments/{p.data['id']}/", {"reference": "TB9"}, format="json").status_code == 400


def test_grn_shows_its_lines(api):
    s, it, po = mk_po(api, qty=5)
    api.post(f"/api/v1/procurement/orders/{po['id']}/approve/")
    line = api.get(f"/api/v1/procurement/orders/{po['id']}/").data["lines"][0]["id"]
    assert api.post(f"/api/v1/procurement/orders/{po['id']}/receive/", {"date": "2026-03-02", "lines": [{"line": line, "qty": 5}]}, format="json").status_code == 201
    g = api.get("/api/v1/procurement/grns/").data["results"][0]
    assert g["lines"][0]["item_name"] == "Cement" and D(str(g["lines"][0]["qty"])) == D("5")
