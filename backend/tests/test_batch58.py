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
    assert by["portals"]["standard"] == "none"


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
    # gross 11,000; taxable 11,000 -> 35% bracket (>= 10,900): 3,850 - 1,500 = 2,350; pension 7% of basic = 700; loan 500 after tax
    assert D(ln["component_earnings"]) == D("1000.00") and D(ln["component_deductions"]) == D("500.00")
    assert D(ln["gross"]) == D("11000.00") and D(ln["income_tax"]) == D("2350.00") and D(ln["net_pay"]) == D("7450.00")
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
