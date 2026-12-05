"""Batch 66: PAYE 2025 table, settings-based withholding, voids, year-end closing, maker-checker, deposit refund method."""
from datetime import date
from decimal import Decimal as D

import pytest

from apps.accounting import services as acc
from apps.accounting.models import Account, AccountingError, AccountingPeriod, FiscalYear, JournalEntry, TaxRate
from apps.accounting.rules import get_settings
from apps.core.exceptions import DomainError
from apps.core.models import Role
from apps.hr import services as hr
from apps.procurement import services as psv
from apps.procurement.models import Supplier
from conftest import client_for, make_user


def _wht_rate(org, pct="3", threshold="0"):
    return TaxRate.objects.create(organization=org, code="WHT", name="Withholding (test)", rate_percent=D(pct), effective_from=date(2026, 1, 1),
                                  is_withholding=True, threshold=D(threshold))


def _bill(api, tin="0012345678", amount="11500", vat="1500"):
    s = api.post("/api/v1/procurement/suppliers/", {"name": f"Supplier {tin or 'none'}", "tin": tin}, format="json").data
    b = api.post("/api/v1/procurement/bills/", {"supplier": s["id"], "date": "2026-03-01", "due_date": "2026-04-01", "amount": amount, "input_vat": vat,
                 "supplier_ref": f"R-{tin or 'x'}"}, format="json")
    assert b.status_code == 201, b.data
    return b.data


# ------------------------------------------------------------------ PAYE
def test_paye_uses_the_2025_table_from_july_2025_and_keeps_the_old_one_before(org):
    hr.ensure_brackets(org)
    assert hr.tax_for(org, D("5000"), date(2026, 3, 31)) == D("500.00")
    assert hr.tax_for(org, D("14000"), date(2026, 3, 31)) == D("2850.00")
    assert hr.tax_for(org, D("2000"), date(2026, 3, 31)) == D("0.00")
    assert hr.tax_for(org, D("5000"), date(2025, 1, 31)) == D("697.50")          # an older month keeps the 2016 table


# ------------------------------------------------------------------ withholding by settings
def test_manual_mode_is_unchanged(org, api):
    b = _bill(api)
    r = api.post(f"/api/v1/procurement/bills/{b['id']}/pay/", {"amount": "11500", "method": "bank_transfer", "date": "2026-03-05", "withholding": "0"}, format="json")
    assert r.status_code == 201 and D(str(r.data["withholding"])) == D("0")


def test_automatic_mode_applies_the_rate_the_no_tin_rule_and_refuses_typed_amounts(org, api):
    _wht_rate(org, "3", "0")
    assert api.patch("/api/v1/accounting/settings/", {"wht_mode": "automatic", "wht_no_tin_percent": "30"}, format="json").status_code == 200
    b = _bill(api)                                           # 11,500 with 1,500 VAT -> base 10,000 -> 3% = 300
    due = api.get(f"/api/v1/procurement/bills/{b['id']}/withholding-due/", {"amount": "11500", "date": "2026-03-05"}).data
    assert due["mode"] == "automatic" and D(due["amount"]) == D("300.00")
    r = api.post(f"/api/v1/procurement/bills/{b['id']}/pay/", {"amount": "11500", "method": "bank_transfer", "date": "2026-03-05", "withholding": "0"}, format="json")
    assert r.status_code == 400                              # a typed amount that differs is refused
    r = api.post(f"/api/v1/procurement/bills/{b['id']}/pay/", {"amount": "11500", "method": "bank_transfer", "date": "2026-03-05"}, format="json")
    assert r.status_code == 201 and D(str(r.data["withholding"])) == D("300.00")
    nt = _bill(api, tin="", amount="5000", vat="0")           # no TIN: 30% of 5,000
    r = api.post(f"/api/v1/procurement/bills/{nt['id']}/pay/", {"amount": "5000", "method": "cash", "date": "2026-03-06"}, format="json")
    assert r.status_code == 201 and D(str(r.data["withholding"])) == D("1500.00")


def test_automatic_mode_with_override_allowed(org, api):
    _wht_rate(org)
    api.patch("/api/v1/accounting/settings/", {"wht_mode": "automatic", "wht_allow_override": True}, format="json")
    b = _bill(api)
    r = api.post(f"/api/v1/procurement/bills/{b['id']}/pay/", {"amount": "11500", "method": "bank_transfer", "date": "2026-03-05", "withholding": "100"}, format="json")
    assert r.status_code == 201 and D(str(r.data["withholding"])) == D("100.00")


# ------------------------------------------------------------------ voids
def _lease_with_invoice(api, mall, vat):
    t = api.post("/api/v1/leasing/tenants/", {"legal_name": "Void Tenant", "kind": "private_company", "tin": "0012345678"}, format="json").data
    l = api.post("/api/v1/leasing/leases/", {"tenant": t["id"], "unit": mall.unit.id, "start_date": "2026-01-01", "end_date": "2026-12-31",
                 "rent_commencement_date": "2026-01-01", "monthly_rent": "10000", "service_charge": "0", "escalation_months": 0}, format="json").data
    api.post(f"/api/v1/leasing/tenants/{t['id']}/approve/"); api.post(f"/api/v1/leasing/leases/{l['id']}/activate/")
    api.post("/api/v1/billing/run/", {"as_of": "2026-01-05"}, format="json")
    inv = api.get("/api/v1/billing/invoices/").data["results"][0]
    return t, l, inv


def test_void_invoice_reverses_the_journal_and_frees_the_period(org, api, mall, vat):
    t, l, inv = _lease_with_invoice(api, mall, vat)
    assert api.post(f"/api/v1/billing/invoices/{inv['id']}/void/", {"reason": ""}, format="json").status_code == 400      # a reason is required
    r = api.post(f"/api/v1/billing/invoices/{inv['id']}/void/", {"reason": "wrong unit", "date": "2026-01-06"}, format="json")
    assert r.status_code == 200 and r.data["status"] == "void"
    row = [r for r in acc.trial_balance(org)["rows"] if r["code"] == "1110"]
    assert not row or row[0]["debit"] == row[0]["credit"]                    # receivable back to zero
    assert api.get("/api/v1/billing/aging/", {"as_of": "2026-02-01"}).data["totals"]["total"] in ("0.00", 0, "0")
    again = api.post("/api/v1/billing/run/", {"as_of": "2026-01-05"}, format="json")
    assert again.status_code in (200, 201)
    assert [i for i in api.get("/api/v1/billing/invoices/").data["results"] if i["status"] == "open"]      # the period can be billed again


def test_void_invoice_refused_when_paid(org, api, mall, vat):
    t, l, inv = _lease_with_invoice(api, mall, vat)
    api.post("/api/v1/billing/payments/", {"tenant": t["id"], "amount": "1000", "method": "cash", "date": "2026-01-06"}, format="json")
    inv = api.get(f"/api/v1/billing/invoices/{inv['id']}/").data
    assert api.post(f"/api/v1/billing/invoices/{inv['id']}/void/", {"reason": "x"}, format="json").status_code == 400


def test_void_receipt_makes_the_invoice_unpaid_again(org, api, mall, vat):
    t, l, inv = _lease_with_invoice(api, mall, vat)
    p = api.post("/api/v1/billing/payments/", {"tenant": t["id"], "amount": inv["total"], "method": "cash", "date": "2026-01-06"}, format="json").data
    assert api.get(f"/api/v1/billing/invoices/{inv['id']}/").data["status"] == "paid"
    r = api.post(f"/api/v1/billing/payments/{p['id']}/void/", {"reason": "bounced cheque"}, format="json")
    assert r.status_code == 200 and r.data["voided"] is True
    got = api.get(f"/api/v1/billing/invoices/{inv['id']}/").data
    assert got["status"] == "open" and D(str(got["amount_paid"])) == D("0")
    assert api.post(f"/api/v1/billing/payments/{p['id']}/void/", {"reason": "again"}, format="json").status_code == 400
    stm = api.get("/api/v1/billing/statement/", {"tenant": t["id"]}).data
    assert not [r for r in stm["rows"] if r["type"] == "Payment"]


def test_void_supplier_payment_reopens_the_bill(org, api):
    b = _bill(api, amount="5000", vat="0")
    p = api.post(f"/api/v1/procurement/bills/{b['id']}/pay/", {"amount": "5000", "method": "cash", "date": "2026-03-05"}, format="json").data
    assert api.get(f"/api/v1/procurement/bills/{b['id']}/").data["status"] == "paid"
    r = api.post(f"/api/v1/procurement/bills/{b['id']}/void-payment/", {"payment": p["id"], "reason": "paid twice"}, format="json")
    assert r.status_code == 200 and r.data["voided"] is True
    got = api.get(f"/api/v1/procurement/bills/{b['id']}/").data
    assert got["status"] == "open" and D(str(got["balance"])) == D("5000")


def test_accountant_can_void_but_a_cashier_cannot(org, api, mall, vat):
    t, l, inv = _lease_with_invoice(api, mall, vat)
    cashier = client_for(make_user(org, Role.CASHIER, "cash66"))
    assert cashier.post(f"/api/v1/billing/invoices/{inv['id']}/void/", {"reason": "x"}, format="json").status_code == 403


# ------------------------------------------------------------------ year-end closing
def _post(org, d, rev=None, exp=None):
    c = Account.objects.get(organization=org, code="1010")
    if rev:
        acc.create_journal(organization=org, date=d, memo="rev", lines=[{"account": c, "debit": D(rev)}, {"account": Account.objects.get(organization=org, code="4900"), "credit": D(rev)}])
    if exp:
        acc.create_journal(organization=org, date=d, memo="exp", lines=[{"account": Account.objects.get(organization=org, code="5300"), "debit": D(exp)}, {"account": c, "credit": D(exp)}])


def test_year_end_closing_moves_profit_to_retained_earnings(org, api):
    _post(org, date(2026, 3, 10), rev="1000", exp="400")
    fy = FiscalYear.objects.get(organization=org, name="FY2026")
    r = api.post(f"/api/v1/accounting/fiscal-years/{fy.id}/close/")
    assert r.status_code == 200 and r.data["is_closed"] is True
    closing = JournalEntry.objects.get(organization=org, source_type="year_end")
    assert closing.date == fy.end_date and closing.status == "posted"
    inc = api.get("/api/v1/accounting/reports/income-statement/", {"start": "2026-01-01", "end": "2026-12-31"}).data
    assert D(str(inc["net_income"])) == D("600.00")                           # the closing entry is not income or expense
    bs = api.get("/api/v1/accounting/reports/balance-sheet/", {"as_of": "2027-03-01"}).data
    assert D(str(bs["current_earnings"])) == D("0.00") and bs["balanced"]
    re_row = [x for x in bs["equity"] if x["code"] == "3100"][0]
    assert D(str(re_row["amount"])) == D("600.00")


def test_closing_is_refused_with_a_draft_and_for_an_accountant(org, api):
    fy = FiscalYear.objects.get(organization=org, name="FY2026")
    c = Account.objects.get(organization=org, code="1010")
    acc.create_journal(organization=org, date=date(2026, 3, 11), memo="d", lines=[{"account": c, "debit": D("5")}, {"account": Account.objects.get(organization=org, code="4900"), "credit": D("5")}], post=False)
    assert api.post(f"/api/v1/accounting/fiscal-years/{fy.id}/close/").status_code == 400
    acct = client_for(make_user(org, Role.ACCOUNTANT, "acct66"))
    assert acct.post(f"/api/v1/accounting/fiscal-years/{fy.id}/close/").status_code == 403
    assert acct.post(f"/api/v1/accounting/fiscal-years/{fy.id}/reopen/", {"reason": "x"}, format="json").status_code == 403


def test_reopen_needs_a_reason_and_reverses_the_closing(org, api):
    _post(org, date(2026, 3, 10), rev="1000", exp="400")
    fy = FiscalYear.objects.get(organization=org, name="FY2026")
    api.post(f"/api/v1/accounting/fiscal-years/{fy.id}/close/")
    assert api.post(f"/api/v1/accounting/fiscal-years/{fy.id}/reopen/", {"reason": ""}, format="json").status_code == 400
    r = api.post(f"/api/v1/accounting/fiscal-years/{fy.id}/reopen/", {"reason": "missed an accrual"}, format="json")
    assert r.status_code == 200 and r.data["is_closed"] is False
    assert JournalEntry.objects.get(organization=org, source_type="year_end").status == "reversed"
    bs = api.get("/api/v1/accounting/reports/balance-sheet/", {"as_of": "2026-12-31"}).data
    assert D(str(bs["current_earnings"])) == D("600.00") and bs["balanced"]


# ------------------------------------------------------------------ maker-checker
def test_manual_journal_needs_a_second_person_when_the_setting_is_on(org, api):
    api.patch("/api/v1/accounting/settings/", {"manual_journal_no_self_post": True}, format="json")
    a1 = client_for(make_user(org, Role.ACCOUNTANT, "maker66")); a2 = client_for(make_user(org, Role.ACCOUNTANT, "checker66"))
    accts = {a["code"]: a["id"] for a in api.get("/api/v1/accounting/accounts/?page_size=200").data["results"]}
    j = a1.post("/api/v1/accounting/journals/", {"date": "2026-03-15", "memo": "m", "lines": [{"account": accts["1010"], "debit": "10"}, {"account": accts["4900"], "credit": "10"}]}, format="json")
    assert j.status_code == 201
    assert a1.post(f"/api/v1/accounting/journals/{j.data['id']}/post/").status_code == 400
    assert a2.post(f"/api/v1/accounting/journals/{j.data['id']}/post/").status_code == 200


# ------------------------------------------------------------------ deposit refund method
def test_deposit_refund_can_be_paid_from_cash(org, api, mall, vat):
    t = api.post("/api/v1/leasing/tenants/", {"legal_name": "Dep Tenant", "kind": "private_company", "tin": "0012345678"}, format="json").data
    l = api.post("/api/v1/leasing/leases/", {"tenant": t["id"], "unit": mall.unit.id, "start_date": "2026-01-01", "end_date": "2026-12-31",
                 "rent_commencement_date": "2026-01-01", "monthly_rent": "10000", "service_charge": "0", "escalation_months": 0}, format="json").data
    api.post(f"/api/v1/leasing/tenants/{t['id']}/approve/"); api.post(f"/api/v1/leasing/leases/{l['id']}/activate/")
    api.post("/api/v1/billing/payments/", {"tenant": t["id"], "lease": l["id"], "amount": "1000", "method": "cash", "purpose": "deposit", "date": "2026-01-02"}, format="json")
    api.post(f"/api/v1/leasing/leases/{l['id']}/terminate/", {"date": "2026-02-01", "reason": "Tenant left"}, format="json")
    r = api.post(f"/api/v1/leasing/leases/{l['id']}/settle-deposit/", {"refund": "1000", "refund_method": "cash", "date": "2026-02-02"}, format="json")
    assert r.status_code == 200, r.data
    row = [r for r in acc.trial_balance(org)["rows"] if r["code"] == "1000"][0]
    assert row["credit"] >= D("1000.00")                                   # the refund left the cash account, not the bank


# ------------------------------------------------------------------ housekeeping list follows the room status
def test_housekeeping_list_finds_dirty_rooms_and_keeps_started_tasks(org, api, hotel):
    from apps.hotel.models import HousekeepingTask, Room
    Room.objects.filter(pk=hotel.r1.pk).update(status="dirty")              # dirty with no task (e.g. moved on the room board)
    rows = api.get("/api/v1/hotel/housekeeping/", {"status": "pending"}).data["results"]
    assert [r["room_number"] for r in rows] == ["301"]
    t = rows[0]
    assert api.post(f"/api/v1/hotel/housekeeping/{t['id']}/start/").status_code == 200
    open_ = [r for r in api.get("/api/v1/hotel/housekeeping/").data["results"] if r["status"] != "done"]
    assert [r["status"] for r in open_] == ["in_progress"]                   # still listed, now ready for 'Mark clean'
    Room.objects.filter(pk=hotel.r1.pk).update(status="available")           # cleaned another way
    api.get("/api/v1/hotel/housekeeping/")
    assert HousekeepingTask.objects.get(pk=t["id"]).status == "done"


# ------------------------------------------------------------------ list speed: query counts do not grow with the number of rows
def test_employee_list_query_count_is_flat(api, django_assert_max_num_queries):
    from tests.test_batch15_hr_companies import mk_emp
    for i in range(2):
        mk_emp(api, full_name=f"Emp {i}")
    with django_assert_max_num_queries(25):
        small = api.get("/api/v1/hr/employees/").data["results"]
    for i in range(8):
        mk_emp(api, full_name=f"More {i}")
    with django_assert_max_num_queries(25):                                  # same ceiling with five times the rows
        big = api.get("/api/v1/hr/employees/").data["results"]
    assert len(small) == 2 and len(big) == 10
    assert {"leave", "component_values", "pension_preview"} <= set(big[0])
    assert big[0]["leave"]["remaining"] == big[0]["leave"]["entitlement"]


def test_department_and_payroll_counts_still_right(api):
    from tests.test_batch15_hr_companies import mk_emp
    d = api.post("/api/v1/hr/departments/", {"name": "Ops"}, format="json").data
    mk_emp(api, department=d["id"]); mk_emp(api, full_name="B", department=d["id"])
    row = [x for x in api.get("/api/v1/hr/departments/").data["results"] if x["id"] == d["id"]][0]
    assert row["employees"] == 2


# ------------------------------------------------------------------ portal logins made by staff, with a printable slip
def test_billing_creates_tenant_login_with_defaults_and_slip(org, tenant, mall, active_lease):
    from conftest import client_for, make_user
    from apps.core.models import Role
    acc = client_for(make_user(org, Role.ACCOUNTANT, "acc-portal"))
    r = acc.post("/api/v1/portals/accounts/create/", {"tenant": tenant.id}, format="json")        # no username, no password: both generated
    assert r.status_code == 201, r.data
    sl = r.data["slip"]
    assert sl["kind"] == "tenant" and len(sl["code"]) == 6 and len(sl["password"]) >= 8
    assert sl["username"] == f"t-{sl['code'].lower()}" and sl["place"] == mall.property.name
    from apps.core.models import User
    u = User.objects.get(username=sl["username"])
    assert u.check_password(sl["password"]) and r.data["must_change_password"] is True
    # the tenant signs in with it, is told to change it, and the flag clears once they do
    t = client_for(u)
    assert t.get("/api/v1/portal/me/").data["must_change_password"] is True
    assert t.post("/api/v1/me/change-password/", {"current": sl["password"], "new": "My-own-pass-9"}, format="json").status_code == 200
    assert t.get("/api/v1/portal/me/").data["must_change_password"] is False


def test_guest_login_is_made_at_check_in_kept_as_history_and_ended_at_check_out(org, hotel):
    from conftest import client_for, make_user
    from datetime import date, timedelta
    from apps.core.models import Role, User
    from apps.hotel import services as hs
    from apps.hotel.models import Guest
    from apps.portals.models import PortalAccount
    g = Guest.objects.create(organization=org, full_name="Sara Tesfaye")
    fd = client_for(make_user(org, Role.RECEPTIONIST, "fd-portal"))
    assert fd.post("/api/v1/portals/accounts/create/", {"guest": g.id}, format="json").status_code == 400      # no manual guest logins

    def stay(a, b):
        r = fd.post("/api/v1/hotel/reservations/", {"hotel": hotel.hotel.id, "room_type": hotel.rt.id, "guest": g.id, "check_in": str(a), "check_out": str(b), "adults": 1}, format="json")
        assert r.status_code == 201, r.data
        return r.data["id"]
    today = date.today()
    r1 = stay(today, today + timedelta(days=1))
    out = fd.post(f"/api/v1/hotel/reservations/{r1}/check-in/", {"room": hotel.r1.id, "date": str(today)}, format="json")
    assert out.status_code == 200, out.data
    s1 = out.data["portal_login"]
    assert s1["username"].startswith("g-") and s1["place"] == "Test Hotel" and s1["stay"] and s1["valid_until"] == str(today + timedelta(days=1))
    guest_client = client_for(User.objects.get(username=s1["username"]))
    assert guest_client.get("/api/v1/portal/me/").data["must_change_password"] is False          # guests keep the temporary password
    # the front desk can print it again, same username and password
    again = fd.post("/api/v1/portals/accounts/stay-login/", {"reservation": r1}, format="json").data["slip"]
    assert again["username"] == s1["username"] and again["password"] == s1["password"]
    # check-out switches it off but keeps it as history
    hs.check_out(hs.Reservation.objects.get(pk=r1), None, today)
    a1 = PortalAccount.objects.get(reservation_id=r1)
    a1.user.refresh_from_db()
    assert a1.ended_at is not None and a1.user.is_active is False and a1.stay_password == s1["password"]
    assert fd.post(f"/api/v1/portals/accounts/{a1.id}/activate/").status_code == 400
    # a later stay of the same guest gets a different username and password
    r2 = stay(today + timedelta(days=10), today + timedelta(days=11))
    s2 = fd.post(f"/api/v1/hotel/reservations/{r2}/check-in/", {"room": hotel.r2.id, "date": str(today + timedelta(days=10))}, format="json").data["portal_login"]
    assert s2["username"] != s1["username"] and s2["password"] != s1["password"]
    rows = fd.get("/api/v1/portals/accounts/").data["results"]
    assert {x["username"] for x in rows} >= {s1["username"], s2["username"]}
    assert [x for x in rows if x["username"] == s1["username"]][0]["stay_password"] == s1["password"]
    acc = client_for(make_user(org, Role.ACCOUNTANT, "acc-sees"))                              # billing staff do not see guests' passwords
    assert all(x["stay_password"] == "" for x in acc.get("/api/v1/portals/accounts/").data["results"])
    from apps.leasing.models import Tenant
    t = Tenant.objects.create(organization=org, legal_name="Acme", trade_name="Acme")
    assert fd.post("/api/v1/portals/accounts/create/", {"tenant": t.id}, format="json").status_code == 403


# ------------------------------------------------------------------ saved things can be edited
def test_package_and_milestone_can_be_edited(api, org, mall):
    from datetime import date, timedelta
    T = date.today()
    pid = api.post("/api/v1/construction/projects/", {"code": "PK1", "name": "Frame job", "property": mall.property.id, "building": mall.building.id, "kind": "vertical_expansion", "budget": "50000"}, format="json").data["id"]
    api.post(f"/api/v1/construction/projects/{pid}/start/")
    wp = api.post(f"/api/v1/construction/projects/{pid}/add-package/", {"name": "Frame", "start_date": str(T), "end_date": str(T + timedelta(days=20)), "contractor": "X"}, format="json").data["id"]
    r = api.post(f"/api/v1/construction/projects/{pid}/update-package/", {"package": wp, "name": "Frame & slab", "start_date": str(T), "end_date": str(T + timedelta(days=30)), "contractor": "Y"}, format="json")
    assert r.status_code == 200, r.data
    assert api.post(f"/api/v1/construction/projects/{pid}/update-package/", {"package": wp, "name": "x", "start_date": str(T), "end_date": str(T - timedelta(days=1))}, format="json").status_code == 400
    ms = api.post(f"/api/v1/construction/projects/{pid}/add-milestone/", {"name": "Slab", "due_date": str(T + timedelta(days=10))}, format="json").data["id"]
    assert api.post(f"/api/v1/construction/projects/{pid}/update-milestone/", {"milestone": ms, "name": "Slab cast", "due_date": str(T + timedelta(days=12))}, format="json").status_code == 200
    tl = api.get(f"/api/v1/construction/projects/{pid}/timeline/").data
    assert tl["packages"][0]["name"] == "Frame & slab" and tl["packages"][0]["contractor"] == "Y" and tl["milestones"][0]["name"] == "Slab cast"
    api.post(f"/api/v1/construction/projects/{pid}/achieve-milestone/", {"milestone": ms, "date": str(T)}, format="json")
    assert api.post(f"/api/v1/construction/projects/{pid}/update-milestone/", {"milestone": ms, "name": "again", "due_date": str(T)}, format="json").status_code == 400


def test_reservation_edit_rules_and_hotel_setup_edit(org, api, hotel):
    from datetime import date, timedelta
    from apps.hotel.models import Guest
    g = Guest.objects.create(organization=org, full_name="Edit Me")
    T = date.today()
    r = api.post("/api/v1/hotel/reservations/", {"hotel": hotel.hotel.id, "room_type": hotel.rt.id, "guest": g.id, "check_in": str(T), "check_out": str(T + timedelta(days=1)), "adults": 1}, format="json").data
    p = api.patch(f"/api/v1/hotel/reservations/{r['id']}/", {"check_out": str(T + timedelta(days=3)), "rate": "2500", "notes": "late arrival"}, format="json")
    assert p.status_code == 200, p.data
    assert p.data["nights"] == 3 and p.data["notes"] == "late arrival"
    assert api.patch(f"/api/v1/hotel/reservations/{r['id']}/", {"check_out": str(T)}, format="json").status_code == 400          # before check-in
    api.post(f"/api/v1/hotel/reservations/{r['id']}/check-in/", {"room": hotel.r1.id, "date": str(T)}, format="json")
    ok = api.patch(f"/api/v1/hotel/reservations/{r['id']}/", {"notes": "wants quiet room", "adults": 2}, format="json")
    assert ok.status_code == 200 and ok.data["adults"] == 2
    assert api.patch(f"/api/v1/hotel/reservations/{r['id']}/", {"rate": "1"}, format="json").status_code == 400                     # in-house: rate stays
    # hotel setup: a room type's name and rate can be changed after saving
    assert api.patch(f"/api/v1/hotel/room-types/{hotel.rt.id}/", {"name": "Deluxe", "base_rate": "3000"}, format="json").status_code == 200
    assert api.patch(f"/api/v1/hotel/rooms/{hotel.r2.id}/", {"number": "399", "bed_configuration": "2 Twin"}, format="json").status_code == 200


def test_work_order_and_penalty_policy_edit(api, org, mall):
    wo = api.post("/api/v1/maintenance/work-orders/", {"title": "Leak", "property": mall.property.id, "priority": "normal"}, format="json")
    assert wo.status_code == 201, wo.data
    assert api.patch(f"/api/v1/maintenance/work-orders/{wo.data['id']}/", {"title": "Leak in hall", "priority": "high"}, format="json").data["priority"] == "high"
    pol = api.post("/api/v1/billing/penalty-policies/", {"name": "Late", "percent_per_period": "1", "period_days": 30, "effective_from": "2026-01-01"}, format="json")
    assert pol.status_code == 201, pol.data
    assert api.patch(f"/api/v1/billing/penalty-policies/{pol.data['id']}/", {"name": "Late rent", "percent_per_period": "2", "cap_percent": "10"}, format="json").status_code == 200
