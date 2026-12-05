"""Batch 58: read-only roles, JSON-only errors, pay components in payroll, pension on the employee record, HR demo data."""
from decimal import Decimal as D

import pytest

from apps.core.models import Role, RolePermission
from conftest import client_for, make_user


def mk_emp(api, **kw):
    body = {"full_name": "Abebe Kebede", "hire_date": "2025-01-01", "basic_salary": "10000", "allowance_nontaxable": "1000"} | kw
    r = api.post("/api/v1/hr/employees/", body, format="json")
    assert r.status_code == 201, r.data
    return r.data


def comp(api, **kw):
    body = {"name": "Transport", "kind": "earning", "calc": "fixed", "taxable": False, "pension_applies": False, "default_amount": "0"} | kw
    r = api.post("/api/v1/hr/components/", body, format="json")
    assert r.status_code == 201, r.data
    return r.data


# ---------------- permissions: none / view only / view and change ----------------
def test_view_only_role_can_read_but_never_write(org, api):
    hr = make_user(org, Role.HR_MANAGER, "hr1")
    RolePermission.objects.create(organization=org, role_code="hr_manager", module="hr", level="read")
    c = client_for(hr)
    assert c.get("/api/v1/hr/employees/").status_code == 200
    r = c.post("/api/v1/hr/employees/", {"full_name": "X Y", "hire_date": "2025-01-01", "basic_salary": "100"}, format="json")
    assert r.status_code == 403
    e = mk_emp(api)
    assert c.patch(f"/api/v1/hr/employees/{e['id']}/", {"job_title": "Boss"}, format="json").status_code == 403
    assert c.delete(f"/api/v1/hr/departments/1/").status_code in (403, 404)


def test_no_access_blocks_reads_and_view_and_change_allows_writes(org, api):
    hr = make_user(org, Role.HR_MANAGER, "hr2")
    c = client_for(hr)
    RolePermission.objects.create(organization=org, role_code="hr_manager", module="hr", level="none")
    assert c.get("/api/v1/hr/employees/").status_code == 403
    RolePermission.objects.filter(organization=org, role_code="hr_manager", module="hr").update(level="write")
    assert c.post("/api/v1/hr/employees/", {"full_name": "X Y", "hire_date": "2025-01-01", "basic_salary": "100"}, format="json").status_code == 201


def test_read_only_user_of_another_role_cannot_post_actions(org, api):
    """A view-only level also stops 'action' endpoints (approve, pay...), not just plain create/update."""
    mk_emp(api)
    run = api.post("/api/v1/hr/payroll/", {"year": 2026, "month": 3}, format="json").data
    fin = make_user(org, Role.FINANCE_MANAGER, "fin1")
    RolePermission.objects.create(organization=org, role_code="finance_manager", module="hr", level="read")
    c = client_for(fin)
    assert c.get(f"/api/v1/hr/payroll/{run['id']}/").status_code == 200
    assert c.post(f"/api/v1/hr/payroll/{run['id']}/approve/", {}, format="json").status_code == 403


def test_profile_reports_the_level_so_the_screens_can_hide_buttons(org):
    u = make_user(org, Role.ACCOUNTANT, "acc1")
    RolePermission.objects.create(organization=org, role_code="accountant", module="billing", level="read")
    me = client_for(u).get("/api/v1/me/").data
    assert me["access"]["billing"] == "read"


def test_permission_screen_tells_what_standard_means(org, api):
    r = api.get("/api/v1/sysadmin/permissions/?role=accountant").data
    by = {m["module"]: m for m in r["modules"]}
    assert by["billing"]["standard"] == "read" and by["hotel"]["standard"] == "read"
    assert by["portals"]["standard"] == "read"


def test_unexpected_server_fault_is_json_not_a_web_page(org, api, monkeypatch):
    from apps.core import dashboard
    monkeypatch.setattr(dashboard, "readable_modules", lambda *a, **k: 1 / 0)
    r = api.get("/api/v1/dashboard/summary/")
    assert r.status_code == 500 and r["Content-Type"].startswith("application/json") and "detail" in r.json()


# ---------------- pay components ----------------
def test_taxable_earning_and_deduction_flow_into_payroll(org, api):
    mk_emp(api, allowance_nontaxable="0")                       # basic 10,000
    e = api.get("/api/v1/hr/employees/").data["results"][0]
    c1 = comp(api, name="Responsibility", taxable=True, pension_applies=False)
    c2 = comp(api, name="Staff loan", kind="deduction", taxable=False)
    r = api.patch(f"/api/v1/hr/employees/{e['id']}/", {"components": [{"component": c1["id"], "amount": 1000}, {"component": c2["id"], "amount": 500}]}, format="json")
    assert r.status_code == 200, r.data
    vals = {v["name"]: D(str(v["amount"])) for v in r.data["component_values"]}
    assert vals == {"Responsibility": D("1000"), "Staff loan": D("500")}
    run = api.post("/api/v1/hr/payroll/", {"year": 2026, "month": 3}, format="json").data
    ln = api.get(f"/api/v1/hr/payroll/{run['id']}/").data["lines"][0]
    # gross 11,000; taxable 11,000 -> 30% bracket (2025 table): 3,300 - 1,350 = 1,950; pension 7% of basic = 700; loan 500 after tax
    assert D(ln["component_earnings"]) == D("1000.00") and D(ln["component_deductions"]) == D("500.00")
    assert D(ln["gross"]) == D("11000.00") and D(ln["income_tax"]) == D("1950.00") and D(ln["net_pay"]) == D("7850.00")
    assert {x["name"] for x in ln["components"]} == {"Responsibility", "Staff loan"}


def test_non_taxable_earning_and_pre_tax_deduction(org, api):
    mk_emp(api, allowance_nontaxable="0")
    e = api.get("/api/v1/hr/employees/").data["results"][0]
    t = comp(api, name="Transport", taxable=False)
    u = comp(api, name="Union dues", kind="deduction", taxable=True)
    api.patch(f"/api/v1/hr/employees/{e['id']}/", {"components": [{"component": t["id"], "amount": 600}, {"component": u["id"], "amount": 100}]}, format="json")
    ln = api.get(f"/api/v1/hr/payroll/{api.post('/api/v1/hr/payroll/', {'year': 2026, 'month': 3}, format='json').data['id']}/").data["lines"][0]
    assert D(ln["gross"]) == D("10600.00")
    assert D(ln["taxable_income"]) == D("9900.00")                  # basic 10,000 - union dues 100 (taken before tax); transport is not taxed


def test_percent_component_and_pension_base(org, api):
    mk_emp(api, allowance_nontaxable="0")
    e = api.get("/api/v1/hr/employees/").data["results"][0]
    c = comp(api, name="Responsibility %", calc="percent_basic", taxable=True, pension_applies=True)
    api.patch(f"/api/v1/hr/employees/{e['id']}/", {"components": [{"component": c["id"], "amount": 10}]}, format="json")
    emp = api.get(f"/api/v1/hr/employees/{e['id']}/").data
    assert D(str(emp["pension_preview"]["employee"])) == D("770.00")       # 7% of (10,000 + 1,000)
    assert D(str(emp["pension_preview"]["employer"])) == D("1210.00")      # 11%
    ln = api.get(f"/api/v1/hr/payroll/{api.post('/api/v1/hr/payroll/', {'year': 2026, 'month': 3}, format='json').data['id']}/").data["lines"][0]
    assert D(ln["employee_pension"]) == D("770.00") and D(ln["employer_pension"]) == D("1210.00")


def test_new_component_gets_default_on_every_employee_and_new_staff(org, api):
    mk_emp(api)
    c = comp(api, name="Meal", default_amount="250")
    e = api.get("/api/v1/hr/employees/").data["results"][0]
    assert D(str(e["component_values"][0]["amount"])) == D("250")
    n = mk_emp(api, full_name="Newcomer")
    assert D(str(next(v for v in n["component_values"] if v["component"] == c["id"])["amount"])) == D("250")


def test_inactive_component_is_ignored_and_used_one_cannot_be_deleted(org, api):
    mk_emp(api)
    c = comp(api, name="Bonus", taxable=True, default_amount="500")
    api.post("/api/v1/hr/payroll/", {"year": 2026, "month": 3}, format="json")
    assert api.delete(f"/api/v1/hr/components/{c['id']}/").status_code == 400     # used in a payroll: switch it off instead
    assert api.patch(f"/api/v1/hr/components/{c['id']}/", {"is_active": False}, format="json").status_code == 200
    run = api.post("/api/v1/hr/payroll/", {"year": 2026, "month": 4}, format="json").data
    assert D(api.get(f"/api/v1/hr/payroll/{run['id']}/").data["lines"][0]["component_earnings"]) == D("0")


def test_component_validation(org, api):
    r = api.post("/api/v1/hr/components/", {"name": "Bad", "kind": "earning", "calc": "percent_basic", "default_amount": "150"}, format="json")
    assert r.status_code == 400
    r = api.post("/api/v1/hr/components/", {"name": "Neg", "kind": "earning", "default_amount": "-5"}, format="json")
    assert r.status_code == 400


# ---------------- demo data ----------------
def test_demo_company_has_hr_data(db):
    from django.core.management import call_command
    from apps.hr.models import Employee, LeaveRequest, PayComponent, PayrollRun
    call_command("seed_demo")
    assert Employee.objects.count() >= 10 and PayComponent.objects.count() >= 3 and LeaveRequest.objects.count() >= 4
    from datetime import date
    if date.today().month > 3:           # in Jan-Mar the earlier months fall in a year that has no open fiscal year
        assert PayrollRun.objects.filter(status="paid").count() >= 2
    assert PayrollRun.objects.filter(status="draft").exists()


def test_hr_demo_command_fills_only_demo_companies_and_is_idempotent(org, db):
    from django.core.management import call_command
    from apps.hr.models import Employee
    from apps.core.models import User
    make_user(org, Role.COMPANY_ADMIN, "adm.x")
    call_command("seed_demo_hr")                                    # not flagged as demo: untouched
    assert Employee.objects.filter(organization=org).count() == 0
    org.is_demo = True
    org.save(update_fields=["is_demo"])
    call_command("seed_demo_hr")
    n = Employee.objects.filter(organization=org).count()
    assert n >= 10 and User.objects.filter(organization=org, role=Role.HR_MANAGER).exists()
    call_command("seed_demo_hr")                                    # second run changes nothing
    assert Employee.objects.filter(organization=org).count() == n


# ---------------- rent VAT paid by the landlord out of the agreed rent ----------------
def test_rent_vat_absorbed_by_landlord(org, vat, active_lease, api):
    from datetime import date
    from apps.accounting import services as acc
    from apps.billing import services as bill
    r = api.patch("/api/v1/accounting/settings/", {"rent_vat_absorbed": True}, format="json")
    assert r.status_code == 200 and r.data["rent_vat_absorbed"] is True
    inv = bill.generate_invoices(org, date(2026, 1, 5))[0]
    # agreed rent 10,000 + service charge 500: the tenant pays exactly 10,500; VAT 15% of that is 1,575 and the landlord pays it out of it
    assert (inv.subtotal, inv.tax_amount, inv.total) == (D("8925.00"), D("1575.00"), D("10500.00"))
    line = inv.lines.get(account_key="rental_income")
    assert (line.amount, line.tax_amount) == (D("8500.00"), D("1500.00"))
    rows = {r["code"]: r for r in acc.trial_balance(org)["rows"]}
    assert rows["1110"]["debit"] == D("10500.00") and rows["4000"]["credit"] == D("8500.00") and rows["2200"]["credit"] == D("1575.00")
    assert acc.trial_balance(org)["balanced"]
    st = bill.tenant_statement(org, inv.tenant)["rows"][0]
    assert (st["net"], st["tax"], st["debit"]) == (D("8925.00"), D("1575.00"), D("10500.00"))
    assert api.get(f"/api/v1/export/tenant-statement/?fmt=xlsx&tenant={inv.tenant_id}").status_code == 200


def test_rent_vat_added_on_top_is_still_the_default(org, vat, active_lease):
    from datetime import date
    from apps.billing import services as bill
    inv = bill.generate_invoices(org, date(2026, 1, 5))[0]
    assert (inv.subtotal, inv.tax_amount, inv.total) == (D("10500.00"), D("1575.00"), D("12075.00"))


# ---------------- pension settings and their own accounts ----------------
def pension_balance(org, code):
    from apps.accounting import services as acc
    row = next((r for r in acc.trial_balance(org)["rows"] if r["code"] == code), None)
    return (row["credit"] - row["debit"]) if row else D("0")


def test_pension_settings_screen_and_changes_flow_into_payroll(org, api):
    r = api.get("/api/v1/hr/pension-settings/").data
    assert (r["employee_percent"], r["employer_percent"], r["reduces_taxable"]) == (7, 11, False)
    assert {a["code"] for a in r["accounts"]} == {"5660", "2271", "2272"}
    assert api.put("/api/v1/hr/pension-settings/", {"employee_percent": 5, "employer_percent": 8}, format="json").status_code == 200
    assert api.put("/api/v1/hr/pension-settings/", {"employee_percent": 99}, format="json").status_code == 400
    mk_emp(api, allowance_nontaxable="0")
    ln = api.get(f"/api/v1/hr/payroll/{api.post('/api/v1/hr/payroll/', {'year': 2026, 'month': 3}, format='json').data['id']}/").data["lines"][0]
    assert D(ln["employee_pension"]) == D("500.00") and D(ln["employer_pension"]) == D("800.00")
    hr = make_user(org, Role.HR_MANAGER, "hr.pen")
    assert client_for(hr).put("/api/v1/hr/pension-settings/", {"employee_percent": 1}, format="json").status_code in (400, 403)   # HR reads, finance changes


def test_employee_and_employer_pension_have_separate_accounts(org, api):
    mk_emp(api, allowance_nontaxable="0")
    pid = api.post("/api/v1/hr/payroll/", {"year": 2026, "month": 3}, format="json").data["id"]
    assert api.post(f"/api/v1/hr/payroll/{pid}/approve/", {}, format="json").status_code == 200
    assert pension_balance(org, "2271") == D("700.00") and pension_balance(org, "2272") == D("1100.00") and pension_balance(org, "2270") == 0
    assert api.post(f"/api/v1/hr/payroll/{pid}/pay/", {"date": "2026-03-31", "method": "bank_transfer"}, format="json").status_code == 200
    assert api.post(f"/api/v1/hr/payroll/{pid}/remit/", {"date": "2026-04-05"}, format="json").status_code == 200
    assert pension_balance(org, "2271") == 0 and pension_balance(org, "2272") == 0


def test_old_company_rules_are_upgraded_once_nothing_is_pending(org, api):
    from apps.accounting import rules
    from apps.accounting.models import PostingRule
    st = rules.get_settings(org)
    # put the company back into the older state: one combined pension account and no marker
    for event, side in (("payroll.approve", "credit"), ("payroll.remit", "debit")):
        r = PostingRule.objects.get(organization=org, event=event, is_default=True)
        r.lines.filter(role="employer_pension_payable").delete()
        ln = r.lines.get(role="employee_pension")
        ln.role, ln.account_key = "pension", "pension_payable"
        ln.save()
    st.seeded_events = [e for e in st.seeded_events if e != rules.PENSION_SPLIT]
    st.save()
    mk_emp(api, allowance_nontaxable="0")
    pid = api.post("/api/v1/hr/payroll/", {"year": 2026, "month": 3}, format="json").data["id"]
    assert api.post(f"/api/v1/hr/payroll/{pid}/approve/", {}, format="json").status_code == 200       # still posts the old way: 2270 holds both
    assert pension_balance(org, "2270") == D("1800.00") and pension_balance(org, "2271") == 0
    rules.get_settings(org)                                                                         # approved but not remitted: not upgraded yet
    assert not PostingRule.objects.get(organization=org, event="payroll.approve", is_default=True).lines.filter(role="employee_pension").exists()
    api.post(f"/api/v1/hr/payroll/{pid}/pay/", {"date": "2026-03-31", "method": "bank_transfer"}, format="json")
    assert api.post(f"/api/v1/hr/payroll/{pid}/remit/", {"date": "2026-04-05"}, format="json").status_code == 200
    assert pension_balance(org, "2270") == 0
    rules.get_settings(org)                                                                         # now it is safe: both rules move to the new accounts
    for event in ("payroll.approve", "payroll.remit"):
        roles = {l.role for l in PostingRule.objects.get(organization=org, event=event, is_default=True).lines.all()}
        assert {"employee_pension", "employer_pension_payable"} <= roles and "pension" not in roles
    pid2 = api.post("/api/v1/hr/payroll/", {"year": 2026, "month": 4}, format="json").data["id"]
    assert api.post(f"/api/v1/hr/payroll/{pid2}/approve/", {}, format="json").status_code == 200
    assert pension_balance(org, "2271") == D("700.00") and pension_balance(org, "2272") == D("1100.00")


# ---------------- the old demo login is gone ----------------
def test_remove_demo_admin_command_only_touches_the_old_demo_login(org):
    from django.core.management import call_command
    from apps.core.models import Organization, User
    demo = Organization.objects.create(name="Demo X", slug="demox", is_demo=True)
    old = User.objects.create_user("admin", password="DemoPass-12345", organization=demo, role=Role.COMPANY_ADMIN)
    kept = User.objects.create_user("admin-kept", password="changed-on-purpose", organization=org, role=Role.COMPANY_ADMIN)
    call_command("remove_demo_admin")
    assert not User.objects.filter(pk=old.pk).exists() or not User.objects.get(pk=old.pk).is_active
    assert User.objects.get(pk=kept.pk).is_active and User.objects.get(pk=kept.pk).check_password("changed-on-purpose")


def test_new_demo_company_has_no_demopass_login(db):
    from django.core.management import call_command
    from apps.core.models import User
    call_command("seed_demo")
    assert not User.objects.filter(username="admin").exists()
    ghost = User.objects.get(username="demo-admin")
    assert not ghost.is_active and not ghost.has_usable_password()


# ---------------- deleting employees, and demo data next to employees somebody saved ----------------
def test_unpaid_employee_can_be_deleted_but_a_paid_one_must_stay(org, api):
    from apps.hr.models import Employee
    a, b = mk_emp(api, full_name="Never Paid"), mk_emp(api, full_name="Paid Once")
    from datetime import date as _d
    from apps.hr import services as hrs
    from apps.hr.models import Employee as _E
    hrs.request_leave(org, _E.objects.get(pk=a["id"]), "annual", _d(2026, 3, 2), _d(2026, 3, 3), 2, "x", None)    # leave on file does not stop the deletion
    assert api.delete(f"/api/v1/hr/employees/{a['id']}/").status_code == 204
    assert not Employee.objects.filter(pk=a["id"]).exists()
    pid = api.post("/api/v1/hr/payroll/", {"year": 2026, "month": 3}, format="json").data["id"]
    r = api.delete(f"/api/v1/hr/employees/{b['id']}/")
    assert r.status_code == 400 and "payroll" in str(r.data).lower() and Employee.objects.filter(pk=b["id"]).exists()
    assert pid


def test_demo_hr_data_is_added_even_when_the_company_already_has_its_own_employees(db):
    from django.core.management import call_command
    from apps.core.models import Organization
    from apps.hr.models import Department, Employee
    org = Organization.objects.create(name="Mine", slug="mine", is_demo=True)
    Employee.objects.create(organization=org, employee_no="EMP-0001", full_name="Saved By Hand", hire_date="2025-01-01", basic_salary=5000)
    Department.objects.create(organization=org, name="Security")
    call_command("seed_demo_hr")
    assert Employee.objects.filter(organization=org, pension_no__startswith="PN-70").count() >= 10
    assert Employee.objects.filter(organization=org, full_name="Saved By Hand").count() == 1
    assert Department.objects.filter(organization=org, name="Security").count() == 1
    n = Employee.objects.filter(organization=org).count()
    call_command("seed_demo_hr")
    assert Employee.objects.filter(organization=org).count() == n
