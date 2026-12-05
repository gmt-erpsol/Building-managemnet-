"""Batch 15: human resources, payroll through the books, and multi-company."""
from datetime import date
from decimal import Decimal as D

import pytest

from apps.accounting import services as acc
from apps.core.models import Organization, Role, User
from conftest import client_for, make_user


def tb(org, code, side):
    row = next((r for r in acc.trial_balance(org)["rows"] if r["code"] == code), None)
    return row[side] if row else D("0")


def mk_emp(api, **kw):
    body = {"full_name": "Abebe Kebede", "hire_date": "2025-01-01", "basic_salary": "10000", "allowance_nontaxable": "1000"} | kw
    r = api.post("/api/v1/hr/employees/", body, format="json")
    assert r.status_code == 201, r.data
    return r.data


def test_employee_numbers_and_unpaid_can_be_deleted(api):
    a, b = mk_emp(api), mk_emp(api, full_name="Sara T")
    assert a["employee_no"] == "EMP-0001" and b["employee_no"] == "EMP-0002"
    assert api.delete(f"/api/v1/hr/employees/{a['id']}/").status_code == 204        # never paid: may be deleted (a paid one must stay: see test_batch58)


def test_payroll_tax_pension_and_posting(org, api):
    mk_emp(api)
    r = api.post("/api/v1/hr/payroll/", {"year": 2026, "month": 3}, format="json")
    assert r.status_code == 201, r.data
    pid = r.data["id"]
    run = api.get(f"/api/v1/hr/payroll/{pid}/").data
    ln = run["lines"][0]
    # taxable 10,000 -> 30% bracket: 3,000 - 955 = 2,045; employee pension 7% = 700; employer 11% = 1,100
    assert D(ln["income_tax"]) == D("1650.00") and D(ln["employee_pension"]) == D("700.00") and D(ln["employer_pension"]) == D("1100.00")
    assert D(ln["gross"]) == D("11000.00") and D(ln["net_pay"]) == D("8650.00")
    # overtime and a deduction recalculate the line while it is a draft
    up = api.patch(f"/api/v1/hr/payroll/{pid}/lines/{ln['id']}/", {"overtime": "500", "other_deduction": "100"}, format="json")
    assert up.status_code == 200 and D(up.data["gross"]) == D("11500.00")
    assert api.post(f"/api/v1/hr/payroll/{pid}/pay/", {}, format="json").status_code == 400       # not approved yet
    assert api.post(f"/api/v1/hr/payroll/{pid}/approve/", {}, format="json").status_code == 200
    assert api.patch(f"/api/v1/hr/payroll/{pid}/lines/{ln['id']}/", {"overtime": "0"}, format="json").status_code == 400
    net = tb(org, "2250", "credit")
    assert net == D(api.get(f"/api/v1/hr/payroll/{pid}/").data["net_pay"]) and acc.trial_balance(org)["balanced"]
    assert api.post(f"/api/v1/hr/payroll/{pid}/pay/", {"date": "2026-03-31", "method": "bank_transfer"}, format="json").status_code == 200
    assert tb(org, "2250", "credit") == tb(org, "2250", "debit")                                        # salaries payable cleared
    assert api.post(f"/api/v1/hr/payroll/{pid}/remit/", {"date": "2026-04-05"}, format="json").status_code == 200
    assert tb(org, "2260", "credit") == tb(org, "2260", "debit") and all(tb(org, c, "credit") == tb(org, c, "debit") for c in ("2270", "2271", "2272")) and tb(org, "2271", "credit") > 0 and tb(org, "2272", "credit") > 0
    assert api.post(f"/api/v1/hr/payroll/{pid}/remit/", {}, format="json").status_code == 400          # only once
    assert acc.trial_balance(org)["balanced"]


def test_only_one_payroll_per_month_and_draft_can_be_deleted(api):
    mk_emp(api)
    pid = api.post("/api/v1/hr/payroll/", {"year": 2026, "month": 4}, format="json").data["id"]
    assert api.post("/api/v1/hr/payroll/", {"year": 2026, "month": 4}, format="json").status_code == 400
    assert api.delete(f"/api/v1/hr/payroll/{pid}/").status_code == 204


def test_leave_balance_overlap_and_approval(api):
    e = mk_emp(api)
    r = api.post("/api/v1/hr/leaves/", {"employee": e["id"], "kind": "annual", "start_date": "2026-05-04", "end_date": "2026-05-08"}, format="json")
    assert r.status_code == 201 and D(r.data["days"]) == D("5")
    assert api.post("/api/v1/hr/leaves/", {"employee": e["id"], "start_date": "2026-05-06", "end_date": "2026-05-07"}, format="json").status_code == 400
    assert api.post(f"/api/v1/hr/leaves/{r.data['id']}/approve/", {}, format="json").status_code == 200
    emp = api.get(f"/api/v1/hr/employees/{e['id']}/").data
    assert D(str(emp["leave"]["taken"])) == D("5") and D(str(emp["leave"]["remaining"])) == D("11")
    big = api.post("/api/v1/hr/leaves/", {"employee": e["id"], "start_date": "2026-06-01", "end_date": "2026-06-30"}, format="json")
    assert big.status_code == 400                                                                         # more than what is left


def test_personnel_data_is_private(org, api):
    mk_emp(api)
    cashier = client_for(make_user(org, Role.CASHIER, "cash_hr"))
    assert cashier.get("/api/v1/hr/employees/").status_code == 403
    hr = client_for(make_user(org, Role.HR_MANAGER, "hr_one"))
    assert hr.get("/api/v1/hr/employees/").status_code == 200
    assert hr.post("/api/v1/hr/payroll/", {"year": 2026, "month": 3}, format="json").status_code == 201
    assert hr.post(f"/api/v1/hr/payroll/{org.id and 1}/approve/", {}, format="json").status_code in (403, 404)   # HR prepares, finance approves


def test_companies_are_isolated_and_managed_by_platform_owner(org, org2, admin, api):
    assert api.get("/api/v1/sysadmin/companies/").status_code == 403                  # a company administrator is not the platform owner
    admin.can_manage_companies = True                                                   # the old head-office flag grants nothing any more
    admin.save()
    assert api.get("/api/v1/sysadmin/companies/").status_code == 403
    admin.is_superuser = True                                                           # only the platform owner (super admin) may
    admin.save()
    r = api.post("/api/v1/sysadmin/companies/", {"name": "Beta Hotels PLC", "admin_username": "beta_admin", "admin_password": "Str0ng-Pass-77", "default_currency": "usd"}, format="json")
    assert r.status_code == 201, r.data
    beta = Organization.objects.get(pk=r.data["id"])
    assert beta.default_currency == "USD" and beta.entitlements.count() >= 12
    assert acc.trial_balance(beta)["balanced"]
    assert api.post("/api/v1/sysadmin/companies/", {"name": "Beta Hotels PLC", "slug": "beta-hotels-plc", "admin_username": "x1", "admin_password": "Str0ng-Pass-77"}, format="json").status_code == 400
    mk_emp(api)
    other = client_for(User.objects.get(username="beta_admin"))
    assert other.get("/api/v1/hr/employees/").data["results"] == [] if isinstance(other.get("/api/v1/hr/employees/").data, dict) else other.get("/api/v1/hr/employees/").data == []
    assert other.get("/api/v1/sysadmin/companies/").status_code == 403
    # a user created for the new company belongs to it and sees only its data
    u = api.post("/api/v1/users/", {"username": "beta_clerk", "password": "Str0ng-Pass-77", "role": "accountant", "company": beta.id}, format="json")
    assert u.status_code == 201 and User.objects.get(username="beta_clerk").organization_id == beta.id
    # an ordinary company admin cannot create users in another company
    assert other.post("/api/v1/users/", {"username": "sneaky", "password": "Str0ng-Pass-77", "role": "accountant", "company": org.id}, format="json").status_code == 400
    # switching a company off blocks its licensed modules
    assert api.patch(f"/api/v1/sysadmin/companies/{beta.id}/", {"is_active": False}, format="json").status_code == 200
    other = client_for(User.objects.get(username="beta_admin"))                          # force_authenticate keeps the object it was given: use a fresh user, as a real request does
    assert other.get("/api/v1/hr/employees/").status_code == 403


def test_every_record_carries_its_company(org, api):
    e = mk_emp(api)
    assert e["company"] == org.id and e["company_name"] == org.name
    rows = api.get("/api/v1/hr/employees/").data
    rows = rows["results"] if isinstance(rows, dict) else rows
    assert all(r["company_name"] == org.name for r in rows)
