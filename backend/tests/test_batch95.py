from datetime import date
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.core.models import Role
from apps.fnb import services as fs
from apps.fnb.models import LeaseFnbTerms
from conftest import client_for, make_user, mk_lease, mk_tenant
from tests.test_batch94 import _cafe

D = Decimal


def test_receipt_numbers_are_gap_free_and_reprints_say_copy(org, hotel, vat, admin):
    o, tea, _ = _cafe(org, hotel)
    nums = []
    for _i in range(2):
        od = fs.open_order(o, admin, "takeaway")
        fs.add_line(od, tea, 1)
        od = fs.pay(od, [{"method": "cash", "amount": 50}], admin, day=date(2026, 3, 10))
        nums.append(od.receipt_no)
    assert nums[0] != nums[1] and nums[0].endswith("000001") and nums[1].endswith("000002")
    first = fs.receipt(od, admin)
    assert first["copy"] is False and D(str(first["total"])) == D("50.00")
    assert fs.receipt(od, admin)["copy"] is True


def test_fiscal_mode_requires_the_machine_number(org, hotel, vat, admin):
    o, tea, _ = _cafe(org, hotel, fiscal_mode="manual")
    od = fs.open_order(o, admin, "takeaway")
    fs.add_line(od, tea, 1)
    with pytest.raises(Exception):
        fs.pay(od, [{"method": "cash", "amount": 50}], admin, day=date(2026, 3, 10))
    paid = fs.pay(od, [{"method": "cash", "amount": 50}], admin, day=date(2026, 3, 10), fiscal_ref="FS-0042")
    assert paid.fiscal_ref == "FS-0042" and fs.receipt(paid, admin)["fiscal_ref"] == "FS-0042"


def test_offline_orders_sync_once(org, hotel, vat, admin):
    o, tea, inj = _cafe(org, hotel)
    batch = [{"client_ref": "till-1-a", "kind": "takeaway", "paid_at": "2026-03-10T09:30:00+03:00", "lines": [{"item": tea.id, "qty": 2}], "tenders": [{"method": "cash", "amount": 100}]},
             {"client_ref": "till-1-b", "kind": "takeaway", "lines": [{"item": 999999, "qty": 1}], "tenders": [{"method": "cash", "amount": 10}]}]
    r = fs.sync_offline(o, admin, batch)
    assert r[0]["ok"] and r[0]["receipt_no"] and not r[1]["ok"]
    again = fs.sync_offline(o, admin, batch[:1])
    assert again[0]["ok"] and again[0]["duplicate"] and o.sales.count() == 1          # sending twice never doubles the sale


def test_declaration_invoice_bills_only_the_top_up_and_fees(org, mall, hotel, vat, admin):
    t = mk_tenant(org, "Cafe Co")
    lease = mk_lease(org, t, mall.unit, monthly_rent=D("20000"))
    o, *_ = _cafe(org, hotel, operator_type="tenant", lease=lease)
    LeaseFnbTerms.objects.create(organization=org, outlet=o, rent_model="percent", percent_rate=D("8"), min_guarantee=D("15000"), software_fee=D("500"))
    d = fs.declare_sales(o, date(2026, 3, 1), date(2026, 3, 31), 400000, admin)
    with pytest.raises(Exception):
        fs.invoice_declaration(d, admin)                                 # not accepted yet
    d.status = "accepted"
    d.save()
    inv = fs.invoice_declaration(d, admin, date(2026, 4, 1))
    assert D(str(inv.subtotal)) == D("12500.00")                         # 32,000 - 20,000 already billed + 500 fee
    with pytest.raises(Exception):
        fs.invoice_declaration(d, admin)                                 # only once


def test_declaration_with_nothing_extra_is_not_invoiced(org, mall, hotel, vat, admin):
    t = mk_tenant(org, "Small Cafe")
    lease = mk_lease(org, t, mall.unit, monthly_rent=D("20000"))
    o, *_ = _cafe(org, hotel, operator_type="tenant", lease=lease)
    LeaseFnbTerms.objects.create(organization=org, outlet=o, rent_model="percent", percent_rate=D("8"), min_guarantee=D("15000"))
    d = fs.declare_sales(o, date(2026, 3, 1), date(2026, 3, 31), 100000, admin)
    d.status = "accepted"
    d.save()
    with pytest.raises(Exception):
        fs.invoice_declaration(d, admin)


def test_portal_files_are_limited_to_own_request_and_safe_types(org, mall, vat):
    from apps.portals import services as pls
    t1, t2 = mk_tenant(org, "T One"), mk_tenant(org, "T Two")
    c1 = client_for(pls.create_account(org, "tone95", "", t1, None, None).user)
    c2 = client_for(pls.create_account(org, "ttwo95", "", t2, None, None).user)
    rid = c1.post("/api/v1/portal/service-requests/", {"type": "payment", "message": "Paid by CBE", "amount": "5000"}, format="json").data["id"]
    slip = SimpleUploadedFile("slip.jpg", b"\xff\xd8\xff fake", content_type="image/jpeg")
    ok = c1.post("/api/v1/portal/files/", {"target": "reqs.Request", "id": rid, "file": slip}, format="multipart")
    assert ok.status_code == 201, ok.data
    bad = c1.post("/api/v1/portal/files/", {"target": "reqs.Request", "id": rid, "file": SimpleUploadedFile("x.exe", b"MZ")}, format="multipart")
    assert bad.status_code == 400
    other = c2.post("/api/v1/portal/files/", {"target": "reqs.Request", "id": rid, "file": SimpleUploadedFile("y.jpg", b"\xff\xd8", content_type="image/jpeg")}, format="multipart")
    assert other.status_code == 400
    fin = client_for(make_user(org, Role.FINANCE_MANAGER, "fin95"))                 # the payment request goes to finance: they can open the slip
    lst = fin.get(f"/api/v1/attachments/?target=reqs.Request&id={rid}")
    assert lst.status_code == 200 and len(lst.data) == 1
    cashier = client_for(make_user(org, Role.CASHIER, "cash95"))
    assert cashier.get(f"/api/v1/attachments/?target=reqs.Request&id={rid}").status_code == 400
