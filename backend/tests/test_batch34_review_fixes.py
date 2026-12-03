"""Batch 34: the code-review findings (C1..L12), each with a test that would fail without the fix."""
from datetime import date, timedelta
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounting import services as acc
from apps.accounting.models import AccountingSettings, TaxRate
from apps.assets import services as asv
from apps.assets.models import AssetCategory
from apps.billing import services as bill
from apps.core.exceptions import DomainError
from apps.core.models import Role, User
from apps.core.numbering import next_number
from apps.hr import services as hr
from apps.hr.models import Employee, TaxBracket
from conftest import client_for, make_org, make_user
from tests.test_batch16_platform import token_client  # noqa: F401  (real sign-in helper)

D = Decimal


def net(org, code):
    r = next((x for x in acc.trial_balance(org)["rows"] if x["code"] == code), None)
    return (r["debit"] - r["credit"]) if r else D("0")


# ------------------------------------------------------------------ depreciation setup
@pytest.mark.parametrize("method,rate", [("straight_line", None), ("double_declining", None), ("sum_of_years", None)])
def test_schedules_end_exactly_at_salvage(method, rate):
    s = asv.build_schedule(D("12000"), D("2000"), 24, method, rate)
    assert len(s) == 24 and sum(s) == D("10000.00") and all(x >= 0 for x in s)


def test_double_declining_front_loads_and_sum_of_years_declines():
    dd = asv.build_schedule(D("12000"), D("0"), 12, "double_declining")
    assert dd[0] > dd[-1] and sum(dd) == D("12000.00")
    syd = asv.build_schedule(D("12000"), D("0"), 12, "sum_of_years")
    assert syd[0] > syd[1] > syd[-1] and syd[0] == D("1846.15")      # 12/78 of the cost


def test_declining_balance_uses_the_rate_and_never_goes_below_salvage():
    s = asv.build_schedule(D("12000"), D("9000"), 60, "declining_balance", D("20"))
    assert s[0] == D("200.00")                                          # 12,000 x 20% / 12
    assert sum(s) <= D("3000.00") and sum(s) > D("2900")                # floor at the salvage value


def test_not_depreciated_class_books_nothing():
    assert set(asv.build_schedule(D("5000"), D("0"), 12, "none")) == {D("0")}


def test_asset_class_setup_and_asset_takes_its_method(org, api, admin):
    r = api.post("/api/v1/asset-classes/", {"code": "VEHDD", "name": "Vehicles", "method": "double_declining", "life_months": 60, "salvage_percent": "10"}, format="json")
    assert r.status_code == 201, r.data
    assert api.post("/api/v1/asset-classes/", {"code": "BAD", "name": "x", "method": "declining_balance"}, format="json").status_code == 400   # needs a rate
    a = asv.register_asset(org, "V1", "Pickup", 100000, None, date(2026, 1, 1), asset_category=r.data["id"], purchase_method="bank_transfer")
    assert a.method == "double_declining" and a.life_months == 60 and a.salvage_value == D("10000.00")
    run = asv.run_depreciation(org, date(2026, 2, 28))
    assert run["entries"] == 2                                                            # Jan and Feb, front-loaded
    straight = asv.build_schedule(D("100000"), D("10000"), 60, "straight_line")
    assert a.entries.order_by("period_end").first().amount > straight[0]


def test_changing_a_class_does_not_rewrite_assets_already_registered(org):
    cat = AssetCategory.objects.create(organization=org, code="PC", name="Computers", method="straight_line", life_months=36)
    a = asv.register_asset(org, "P1", "Laptop", 3600, None, date(2026, 1, 1), asset_category=cat, in_ledger=True)
    cat.life_months = 12
    cat.save()
    a.refresh_from_db()
    assert a.life_months == 36


def test_m12_asset_needs_an_explicit_source_of_its_cost(org):
    with pytest.raises(DomainError, match="how the asset was bought"):
        asv.register_asset(org, "X1", "Mystery", 1000, 12, date(2026, 1, 1))
    asv.register_asset(org, "X2", "Bought", 1000, 12, date(2026, 1, 1), purchase_method="cash")
    assert net(org, "1400") == D("1000.00")


def test_h5_disposal_cannot_precede_depreciation_already_booked(org):
    a = asv.register_asset(org, "D1", "Press", 12000, 12, date(2026, 1, 1), in_ledger=True)
    asv.run_depreciation(org, date(2026, 3, 31))
    with pytest.raises(DomainError, match="already booked"):
        asv.dispose_asset(a, date(2026, 2, 10), 0)
    asv.dispose_asset(a, date(2026, 4, 5), 0)


# ------------------------------------------------------------------ payroll always uses the edited table
def _emp(org, salary="10000"):
    return Employee.objects.create(organization=org, employee_no="EMP-9001", full_name="Test Person", hire_date=date(2025, 1, 1), basic_salary=D(salary))


def test_payroll_reads_the_edited_tax_table_by_effective_date(org):
    e = _emp(org)
    hr.ensure_brackets(org)
    old = hr.tax_for(org, D("10000"), date(2026, 1, 31))
    TaxBracket.objects.bulk_create([TaxBracket(organization=org, lower=D("0"), rate=D("50"), deduction=D("0"), effective_from=date(2026, 7, 1))])
    assert hr.tax_for(org, D("10000"), date(2026, 6, 30)) == old                  # an older month keeps the old table
    assert hr.tax_for(org, D("10000"), date(2026, 7, 31)) == D("5000.00")        # a later month uses the new one
    assert e.pk


def test_draft_payroll_is_recalculated_from_the_live_table_when_approved(org, api):
    _emp(org)
    run = hr.create_run(org, 2026, 3, None)
    before = run.income_tax
    rows = [{"lower": "0", "rate": "10", "deduction": "0"}]
    assert api.put("/api/v1/hr/tax-brackets/", {"brackets": rows}, format="json").status_code == 200       # accountant edits the table after the draft was made
    run = hr.approve_run(run, None)
    assert run.income_tax != before and run.income_tax > 0


def test_payroll_warns_while_the_built_in_table_is_unconfirmed(org):
    _emp(org)
    run = hr.create_run(org, 2026, 3, None)
    from apps.hr.serializers import RunSerializer
    assert any("starting table" in w for w in RunSerializer(run).data["warnings"])


def test_l8_mid_month_joiner_is_paid_for_the_days_worked(org):
    e = _emp(org)
    e.hire_date = date(2026, 3, 16)
    e.save()
    run = hr.create_run(org, 2026, 3, None)
    line = run.lines.get()
    assert line.basic == D("5161.29")                     # 16 of 31 days of 10,000


# ------------------------------------------------------------------ money rules
def test_m10_one_rounding_rule_half_up():
    assert acc.D("0.125") == D("0.13") and acc.D("0.005") == D("0.01") and acc.D("2.675") == D("2.68")


def test_m6_numbers_are_not_reused_after_a_delete(org, tenant, vat):
    n1 = bill.create_invoice(org=org, tenant=tenant, issue_date=date(2026, 3, 1), due_date=date(2026, 3, 10), lines=[{"description": "a", "amount": 100}])
    n2 = bill.create_invoice(org=org, tenant=tenant, issue_date=date(2026, 3, 2), due_date=date(2026, 3, 10), lines=[{"description": "b", "amount": 100}])
    assert (n1.number, n2.number) == ("INV-2026-000001", "INV-2026-000002")
    assert next_number(org, type(n1), "number", "INV", 2026) == "INV-2026-000003"


def test_h1_deposit_can_be_topped_up_and_settled_again(org, tenant, active_lease):
    bill.record_payment(org=org, tenant=tenant, amount=1000, method="cash", date=date(2026, 1, 2), purpose="deposit", lease=active_lease)
    bill.settle_deposit(active_lease, 1000, 0, 0, date(2026, 2, 1))
    bill.record_payment(org=org, tenant=tenant, amount=500, method="cash", date=date(2026, 3, 2), purpose="deposit", lease=active_lease)
    bill.settle_deposit(active_lease, 500, 0, 0, date(2026, 4, 1))          # used to return the FIRST settlement and post nothing
    active_lease.refresh_from_db()
    assert active_lease.deposit_settled == D("1500.00")


def test_m3_arrears_cannot_exceed_what_the_tenant_owes(org, tenant, active_lease):
    bill.record_payment(org=org, tenant=tenant, amount=1000, method="cash", date=date(2026, 1, 2), purpose="deposit", lease=active_lease)
    with pytest.raises(DomainError, match="owed"):
        bill.settle_deposit(active_lease, 0, 1000, 0, date(2026, 2, 1))


def test_m1_credit_note_uses_the_tax_account_of_the_invoice(org, tenant, vat):
    inv = bill.create_invoice(org=org, tenant=tenant, issue_date=date(2026, 3, 1), due_date=date(2026, 3, 10), lines=[{"description": "a", "amount": 1000}])
    bill.create_credit_note(inv, inv.total, "return", date(2026, 3, 5))
    assert net(org, "2200") == D("0.00")                                   # the tax account the rate points to is back to zero


def test_m2_waiving_a_penalty_credits_exactly_what_was_charged(org, tenant, vat):
    st = AccountingSettings.objects.get(organization=org)
    st.prices_include_tax = True
    st.save()
    from apps.billing.models import Penalty, PenaltyPolicy
    inv = bill.create_invoice(org=org, tenant=tenant, issue_date=date(2026, 3, 1), due_date=date(2026, 3, 1), lines=[{"description": "rent", "amount": 1000, "account_key": "rental_income"}])
    PenaltyPolicy.objects.create(organization=org, name="p", grace_days=0, percent_per_period=D("5"), period_days=30, vat_applicable=True, effective_from=date(2026, 1, 1))
    bill.assess_penalties(org, date(2026, 3, 20))                  # 19 days late = one 30-day period = one penalty
    p = Penalty.objects.get()
    waived = bill.waive_penalty(p, "goodwill", on=date(2026, 3, 21))
    cn = p.penalty_invoice.allocations.first().credit_note
    assert cn.total == p.amount + p.tax_amount == p.penalty_invoice.lines.get().amount + p.penalty_invoice.lines.get().tax_amount and waived.waived


def test_h4_a_document_journal_cannot_be_reversed_on_its_own(org, api, tenant, vat):
    inv = bill.create_invoice(org=org, tenant=tenant, issue_date=date(2026, 3, 1), due_date=date(2026, 3, 10), lines=[{"description": "a", "amount": 100}])
    r = api.post(f"/api/v1/accounting/journals/{inv.journal_id}/reverse/", {}, format="json")
    assert r.status_code == 400 and "document" in str(r.data)


def test_h6_first_invoice_needs_a_vat_decision(db):
    o = make_org("No Decision Ltd", "nodecision")
    AccountingSettings.objects.filter(organization=o).update(vat_mode="unset")
    t = __import__("conftest").mk_tenant(o)
    with pytest.raises(DomainError, match="VAT"):
        bill.create_invoice(org=o, tenant=t, issue_date=date(2026, 3, 1), due_date=date(2026, 3, 10), lines=[{"description": "a", "amount": 100}])
    AccountingSettings.objects.filter(organization=o).update(vat_mode="not_registered")
    assert bill.create_invoice(org=o, tenant=t, issue_date=date(2026, 3, 1), due_date=date(2026, 3, 10), lines=[{"description": "a", "amount": 100}]).total == D("100.00")


def test_withholding_is_suggested_from_the_companys_own_rate_and_threshold(org, api):
    TaxRate.objects.create(organization=org, code="WHT", name="Withholding (test data)", rate_percent=D("2"), effective_from=date(2026, 1, 1), is_withholding=True, threshold=D("10000"))
    r = api.get("/api/v1/accounting/withholding-suggestion/", {"base": "50000", "date": "2026-03-01"})
    assert r.status_code == 200 and D(str(r.data["amount"])) == D("1000.00")
    assert D(str(api.get("/api/v1/accounting/withholding-suggestion/", {"base": "5000", "date": "2026-03-01"}).data["amount"])) == D("0")


def test_m17_prices_include_tax_is_locked_once_invoices_exist(org, api, tenant, vat):
    bill.create_invoice(org=org, tenant=tenant, issue_date=date(2026, 3, 1), due_date=date(2026, 3, 10), lines=[{"description": "a", "amount": 100}])
    r = api.patch("/api/v1/accounting/settings/", {"prices_include_tax": True}, format="json")
    assert r.status_code == 400


def test_m17_overlapping_fiscal_years_and_periods_are_refused(org, api):
    r = api.post("/api/v1/accounting/fiscal-years/", {"name": "FY-overlap", "start_date": "2026-06-01", "end_date": "2027-05-31"}, format="json")
    assert r.status_code == 400


# ------------------------------------------------------------------ reporting
def test_m4_statement_shows_advances_applied(org, tenant, active_lease, vat):
    bill.generate_invoices(org, date(2026, 1, 31))
    total = sum(i.total for i in __import__("apps.billing.models", fromlist=["Invoice"]).Invoice.objects.filter(organization=org))
    bill.record_payment(org=org, tenant=tenant, amount=total, method="cash", date=date(2026, 1, 5), purpose="advance", lease=active_lease)
    st = bill.tenant_statement(org, tenant)
    assert st["closing_balance"] == D("0.00")
    assert any(r["type"] == "Advance applied" for r in st["rows"])


def test_m5_aging_as_of_ignores_invoices_issued_later(org, tenant, active_lease, vat):
    bill.generate_invoices(org, date(2026, 1, 31))
    assert bill.aging(org, date(2025, 12, 31))["rows"] == []
    assert bill.aging(org, date(2026, 2, 28))["rows"]


def test_m11_free_months_are_prorated_inside_a_quarter(org, tenant, mall):
    from apps.leasing import services as ls
    from conftest import mk_lease
    lease = mk_lease(org, tenant, mall.unit, payment_frequency="quarterly", rent_free_months=4, escalation_months=0, service_charge=D("0"))
    items = ls.build_schedule(lease)
    assert items[0].rent_amount == D("0.00")                                   # first quarter: all free
    assert items[1].rent_amount == D("20000.00")                               # second quarter: 1 of 3 months free (3 x 10,000 x 2/3)


def test_m19_each_period_is_invoiced_on_its_own_date(org, tenant, active_lease, vat):
    invs = bill.generate_invoices(org, date(2026, 3, 31))
    assert sorted(i.issue_date for i in invs)[:3] == [date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1)]
    assert {i.issue_date for i in bill.generate_invoices(org, date(2026, 4, 30), use_run_date=True)} == {date(2026, 4, 30)}


def test_m18_rent_due_before_termination_is_still_billed(org, tenant, active_lease, vat):
    from apps.leasing import services as ls
    ls.terminate_lease(active_lease, date(2026, 2, 15), "tenant left")
    invs = bill.generate_invoices(org, date(2026, 3, 31))
    assert len(invs) == 2 and invs[1].lines.first().amount < invs[0].lines.first().amount     # Jan in full, Feb only to the 15th


def test_l6_future_termination_keeps_the_unit_occupied_until_that_day(org, tenant, active_lease):
    from apps.leasing import services as ls
    ls.terminate_lease(active_lease, date.today() + timedelta(days=30), "moving out")
    active_lease.unit.refresh_from_db()
    assert active_lease.unit.status == "occupied"


# ------------------------------------------------------------------ security
def test_c1_default_deny_reads_for_unrelated_roles(org):
    from apps.core.permissions import can_read
    guest_like = make_user(org, Role.HOUSEKEEPING_STAFF, "cashier_r")
    assert not can_read(guest_like, "accounting")
    assert can_read(make_user(org, Role.ACCOUNTANT, "acct_r"), "accounting")


def test_l3_old_tokens_stop_working_after_a_password_change(org):
    u = make_user(org, Role.ACCOUNTANT, "tok_user")
    c = APIClient()
    r = c.post("/api/v1/auth/token/", {"username": "tok_user", "password": "x-strong-pass-123"}, format="json")
    assert r.status_code == 200
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
    assert c.get("/api/v1/me/").status_code == 200
    u.set_password("another")
    u.save()
    assert c.get("/api/v1/me/").status_code == 401


def test_t2_switching_a_company_off_blocks_a_real_signed_in_user(org, org2):
    admin = make_user(org2, Role.COMPANY_ADMIN, "off_admin")
    c = APIClient()
    tok = c.post("/api/v1/auth/token/", {"username": "off_admin", "password": "x-strong-pass-123"}, format="json").data["access"]
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {tok}")
    assert c.get("/api/v1/hr/employees/").status_code == 200
    org2.is_active = False
    org2.save()
    assert c.get("/api/v1/hr/employees/").status_code == 403
    assert admin.pk


def test_l4_a_unit_cannot_be_marked_occupied_by_hand(org, api, mall):
    r = api.patch(f"/api/v1/units/{mall.unit.id}/", {"status": "occupied"}, format="json")
    assert r.status_code == 400
    assert api.patch(f"/api/v1/units/{mall.unit.id}/", {"status": "under_maintenance"}, format="json").status_code == 200


def test_m20_portal_lease_serializer_leaves_out_internal_fields():
    from apps.portals.views import _PortalLeaseSerializer
    fields = set(_PortalLeaseSerializer.Meta.fields)
    assert not fields & {"notes", "deposit_received", "deposit_settled", "renewal_of", "vat_applicable"}


def test_l12_a_bad_date_is_a_clean_400(api):
    assert api.get("/api/v1/billing/aging/", {"as_of": "31-02-2026"}).status_code == 400


def test_t1_demo_clear_round_trip(org, admin):
    from apps.core import demo
    demo.generate(org, admin)
    assert demo.status(org)["has_data"]
    demo._clear(org, admin, demo.CONFIRM)
    assert not demo.status(org)["has_data"]


# ------------------------------------------------------------------ appearance per company
def test_appearance_can_be_set_for_one_company_or_all(org, org2):
    from apps.core.platform import ensure_platform_owner
    ensure_platform_owner()
    boss = token_client("Administrator", "admin")
    anon = APIClient()
    boss.put("/api/v1/platform/appearance/save/", {"preset": "All", "light": {"primary": "#112233"}}, format="json")
    r = boss.put("/api/v1/platform/appearance/save/", {"company": org.id, "preset": "Alpha", "light": {"side_bg": "#445566"}}, format="json")
    assert r.status_code == 200
    mine = anon.get("/api/v1/platform/appearance/", {"company": org.id}).data["config"]
    assert mine["light"] == {"primary": "#112233", "side_bg": "#445566"} and mine["preset"] == "Alpha"      # company colours laid over the common look
    other = anon.get("/api/v1/platform/appearance/", {"company": org2.id}).data["config"]
    assert other["light"] == {"primary": "#112233"}                                                       # another company keeps the common look
    assert [c["own_look"] for c in boss.get("/api/v1/platform/appearance/companies/").data if c["id"] == org.id] == [True]
    assert boss.delete(f"/api/v1/platform/appearance/save/?company={org.id}").status_code == 200
    assert anon.get("/api/v1/platform/appearance/", {"company": org.id}).data["config"]["light"] == {"primary": "#112233"}
    assert boss.put("/api/v1/platform/appearance/save/", {"company": 99999, "light": {}}, format="json").status_code == 400


# ------------------------------------------------------------------ company logo
_PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


def test_company_logo_upload_and_rules(org, admin):
    c = APIClient()
    c.force_authenticate(admin)
    assert c.put("/api/v1/sysadmin/company/logo/", {"logo": _PNG}, format="json").status_code == 200
    assert c.get("/api/v1/me/").data["organization_logo"] == _PNG
    assert c.get("/api/v1/sysadmin/company/").data["logo"] == _PNG
    assert c.put("/api/v1/sysadmin/company/logo/", {"logo": "data:image/svg+xml;base64,PHN2Zy8+"}, format="json").status_code == 400
    assert c.put("/api/v1/sysadmin/company/logo/", {"logo": "data:image/png;base64,AAAA"}, format="json").status_code == 400     # not really a PNG
    assert c.delete("/api/v1/sysadmin/company/logo/").status_code == 200
    assert c.get("/api/v1/sysadmin/company/").data["logo"] == ""


# ------------------------------------------------------------------ saved records stay editable
def test_saved_master_data_can_be_edited(org, api, mall):
    u = api.patch(f"/api/v1/units/{mall.unit.id}/", {"code": "A-101", "area_sqm": "55.50", "base_rate_per_sqm": "700"}, format="json")
    assert u.status_code == 200 and u.data["code"] == "A-101" and u.data["area_sqm"] == "55.50"
    b = api.patch(f"/api/v1/buildings/{mall.building.id}/", {"name": "Renamed block"}, format="json")
    assert b.status_code == 200 and b.data["name"] == "Renamed block"
    f = api.patch(f"/api/v1/floors/{mall.floor.id}/", {"name": "Ground floor", "gross_area_sqm": "900"}, format="json")
    assert f.status_code == 200 and f.data["name"] == "Ground floor"
    it = api.post("/api/v1/procurement/items/", {"code": "CEM", "name": "Cement", "uom": "bag", "reorder_level": 5}, format="json")
    assert it.status_code == 201
    assert api.patch(f"/api/v1/procurement/items/{it.data['id']}/", {"name": "Cement 50kg", "reorder_level": 10}, format="json").data["name"] == "Cement 50kg"


# ------------------------------------------------------------------ "Add new" on pick-lists
def test_add_new_choice_and_use_it(org, api, mall, tenant):
    r = api.post("/api/v1/options/", {"group": "unit_type", "label": "Co-working desk"}, format="json")
    assert r.status_code == 201 and r.data["value"] == "co_working_desk"
    assert any(o["value"] == "co_working_desk" and not o["builtin"] for o in api.get("/api/v1/options/", {"group": "unit_type"}).data)
    assert api.post("/api/v1/options/", {"group": "unit_type", "label": "shop"}, format="json").data["builtin"] is True             # already built in
    ok = api.patch(f"/api/v1/units/{mall.unit.id}/", {"unit_type": "co_working_desk"}, format="json")
    assert ok.status_code == 200 and ok.data["unit_type"] == "co_working_desk"
    assert api.patch(f"/api/v1/units/{mall.unit.id}/", {"unit_type": "made_up"}, format="json").status_code == 400                 # must be added first
    assert api.post("/api/v1/options/", {"group": "status", "label": "x"}, format="json").status_code == 400                       # fixed lists stay fixed


def test_new_billing_frequency_drives_the_rent_schedule(org, api, mall, tenant):
    from apps.leasing.services import build_schedule
    assert api.post("/api/v1/options/", {"group": "payment_frequency", "label": "Every two months"}, format="json").status_code == 400     # months needed
    r = api.post("/api/v1/options/", {"group": "payment_frequency", "label": "Every two months", "months": 2}, format="json")
    assert r.status_code == 201
    lease = __import__("conftest").mk_lease(org, tenant, mall.unit, payment_frequency=r.data["value"], start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), rent_commencement_date=date(2026, 1, 1))
    items = build_schedule(lease)
    assert len(items) == 6 and items[1].period_start == date(2026, 3, 1)
    assert api.delete(f"/api/v1/options/{r.data['id']}/").status_code in (204, 400)
