"""Batch 12: system administration - custom roles, permission levels, approval workflows, settings, audit."""
import pytest

from apps.core.models import ApprovalRequest, AuditLog, CustomRole, Role, RolePermission, User
from apps.procurement.models import Supplier
from conftest import client_for, make_user

BASE = "/api/v1/sysadmin"


@pytest.fixture
def cashier(org):
    return make_user(org, Role.CASHIER, "cash_x")


@pytest.fixture
def supplier(org):
    return Supplier.objects.create(organization=org, name="Addis Hardware")


def test_only_the_company_admin_can_use_system_administration(org, cashier):
    c = client_for(cashier)
    for url in ("/overview/", "/role-catalogue/", "/settings/", "/audit/", "/permission-matrix/"):
        assert c.get(BASE + url).status_code == 403, url
    assert c.post(BASE + "/roles/", {"code": "x", "name": "X", "base_role": "cashier"}, format="json").status_code == 403


def test_custom_role_and_permission_levels_are_enforced(org, api, cashier):
    r = api.post(BASE + "/roles/", {"code": "counter_clerk", "name": "Counter clerk", "base_role": "cashier"}, format="json")
    assert r.status_code == 201, r.data
    u = api.post("/api/v1/users/", {"username": "clerk1", "password": "Str0ng-Pass-9917", "custom_role": r.data["id"]}, format="json")
    assert u.status_code == 201 and u.data["role"] == "cashier" and u.data["role_label"] == "Counter clerk"
    clerk = client_for(User.objects.get(username="clerk1"))
    assert clerk.get("/api/v1/billing/invoices/").status_code == 200                              # default behaviour first
    # no access to billing at all
    assert api.put(BASE + "/permissions/", {"role": "counter_clerk", "levels": {"billing": "none"}}, format="json").status_code == 200
    assert clerk.get("/api/v1/billing/invoices/").status_code == 403
    assert client_for(cashier).get("/api/v1/billing/invoices/").status_code == 200                # the built-in cashier role is untouched
    # view only
    api.put(BASE + "/permissions/", {"role": "counter_clerk", "levels": {"billing": "read"}}, format="json")
    assert clerk.get("/api/v1/billing/invoices/").status_code == 200
    assert clerk.post("/api/v1/billing/invoices/", {}, format="json").status_code == 403
    # back to the defaults
    api.put(BASE + "/permissions/", {"role": "counter_clerk", "levels": {"billing": "default"}}, format="json")
    assert not RolePermission.objects.filter(organization=org, role_code="counter_clerk").exists()
    me = clerk.get("/api/v1/me/").data
    assert me["custom_role_name"] == "Counter clerk" and me["access"] == {}
    assert AuditLog.objects.filter(organization=org, action="permissions.update").count() == 3


def test_built_in_role_can_be_restricted_but_not_the_admin(org, api, cashier):
    api.put(BASE + "/permissions/", {"role": "cashier", "levels": {"billing": "none"}}, format="json")
    c = client_for(cashier)
    assert c.get("/api/v1/billing/invoices/").status_code == 403
    assert c.get("/api/v1/me/").data["access"] == {"billing": "none"}
    assert api.put(BASE + "/permissions/", {"role": "company_admin", "levels": {"billing": "none"}}, format="json").status_code == 400
    assert api.put(BASE + "/permissions/", {"role": "cashier", "levels": {"nonsense": "none"}}, format="json").status_code == 400
    assert api.put(BASE + "/permissions/", {"role": "cashier", "levels": {"billing": "maybe"}}, format="json").status_code == 400
    assert api.get("/api/v1/billing/invoices/").status_code == 200                                # the admin is never locked out


def test_custom_role_rules(org, api, cashier):
    assert api.post(BASE + "/roles/", {"code": "cashier", "name": "Dup", "base_role": "cashier"}, format="json").status_code == 400      # code of a built-in role
    assert api.post(BASE + "/roles/", {"code": "boss", "name": "Boss", "base_role": "company_admin"}, format="json").status_code == 400
    r = api.post(BASE + "/roles/", {"code": "temp", "name": "Temp", "base_role": "auditor"}, format="json").data
    api.post("/api/v1/users/", {"username": "tmp1", "password": "Str0ng-Pass-9917", "custom_role": r["id"]}, format="json")
    assert api.delete(f"{BASE}/roles/{r['id']}/").status_code == 400                               # still has a user
    uid = User.objects.get(username="tmp1").id
    assert api.patch(f"/api/v1/users/{uid}/", {"custom_role": None, "role": "accountant"}, format="json").data["role_label"] == "Accountant"
    assert api.delete(f"{BASE}/roles/{r['id']}/").status_code == 204
    cat = api.get(BASE + "/role-catalogue/").data
    assert any(x["code"] == "cashier" and x["user_count"] == 1 for x in cat) and not any(x["code"] == "temp" for x in cat)


def test_approval_workflow_for_supplier_bills(org, api, supplier):
    acct, fm = make_user(org, Role.ACCOUNTANT, "acc_w"), make_user(org, Role.FINANCE_MANAGER, "fm_w")
    pol = api.post(BASE + "/workflows/", {"name": "Big bills", "event": "supplier.bill", "min_amount": "1000", "approver_role": "finance_manager"}, format="json")
    assert pol.status_code == 201, pol.data
    a, f = client_for(acct), client_for(fm)
    body = {"supplier": supplier.id, "amount": 5000, "date": "2026-03-10", "due_date": "2026-03-31", "supplier_ref": "W-1"}
    small = dict(body, amount=500, supplier_ref="W-0")
    assert a.post("/api/v1/procurement/bills/", small, format="json").status_code == 201          # below the limit
    r = a.post("/api/v1/procurement/bills/", body, format="json")
    assert r.status_code == 409 and r.data["approval_needed"]
    rid = r.data["approval_request"]
    assert a.post("/api/v1/procurement/bills/", body, format="json").data["approval_request"] == rid   # same request, not a new one
    assert ApprovalRequest.objects.filter(organization=org).count() == 1
    assert a.post(f"/api/v1/approvals/{rid}/approve/", {}, format="json").status_code == 400    # the requester's role cannot approve
    assert [x["id"] for x in f.get("/api/v1/approvals/?scope=waiting").data["results"]] == [rid]
    assert f.post(f"/api/v1/approvals/{rid}/approve/", {"note": "ok"}, format="json").status_code == 200
    assert a.post("/api/v1/procurement/bills/", body, format="json").status_code == 201           # goes through once
    assert a.post("/api/v1/procurement/bills/", body, format="json").status_code == 409           # the approval was used up: a new request is needed
    assert ApprovalRequest.objects.get(pk=rid).status == "used"
    # the approver acts directly
    assert f.post("/api/v1/procurement/bills/", dict(body, supplier_ref="W-2"), format="json").status_code == 201
    # a rejected request does not release the action
    r2 = a.post("/api/v1/procurement/bills/", dict(body, supplier_ref="W-3", amount=7000), format="json").data["approval_request"]
    assert f.post(f"/api/v1/approvals/{r2}/reject/", {"note": "no"}, format="json").status_code == 200
    assert a.post("/api/v1/procurement/bills/", dict(body, supplier_ref="W-3", amount=7000), format="json").status_code == 409


def test_workflow_validation_and_isolation(org, org2, api, api2):
    assert api.post(BASE + "/workflows/", {"name": "x", "event": "made.up", "min_amount": 1, "approver_role": "finance_manager"}, format="json").status_code == 400
    assert api.post(BASE + "/workflows/", {"name": "x", "event": "supplier.bill", "min_amount": 1, "approver_role": "ghost"}, format="json").status_code == 400
    assert api.post(BASE + "/workflows/", {"name": "x", "event": "supplier.bill", "min_amount": -5, "approver_role": "finance_manager"}, format="json").status_code == 400
    p = api.post(BASE + "/workflows/", {"name": "x", "event": "hotel.discount", "min_amount": 100, "approver_role": "hotel_manager"}, format="json").data
    assert api2.get(BASE + "/workflows/").data["results"] == []
    assert api2.patch(f"{BASE}/workflows/{p['id']}/", {"is_active": False}, format="json").status_code == 404
    assert len(api.get(BASE + "/workflows/events/").data) == 4


def test_settings_footer_and_security(org, api, cashier):
    s = {x["key"]: x for x in api.get(BASE + "/settings/").data}
    assert s["ui.sidebar_default"]["value"] == "collapsed" and "{year}" in s["brand.footer_left"]["value"]
    assert api.patch(BASE + "/settings/", {"values": {"brand.footer_right": "Alpha Malls PLC", "security.idle_timeout_minutes": 15, "brand.primary_color": "#0f9d58"}}, format="json").status_code == 200
    me = client_for(cashier).get("/api/v1/me/").data["settings"]
    assert me["brand.footer_right"] == "Alpha Malls PLC" and me["security.idle_timeout_minutes"] == 15 and "security.password_min_length" not in me
    for bad in ({"brand.primary_color": "green"}, {"security.idle_timeout_minutes": 99999}, {"ui.sidebar_default": "half"}, {"nope": 1}, {"brand.footer_enabled": "yes"}):
        assert api.patch(BASE + "/settings/", {"values": bad}, format="json").status_code == 400, bad
    # password length is a company setting
    api.patch(BASE + "/settings/", {"values": {"security.password_min_length": 14}}, format="json")
    r = api.post("/api/v1/users/", {"username": "pw1", "password": "Str0ng-Pass-9", "role": "auditor"}, format="json")
    assert r.status_code == 400 and "14" in str(r.data)
    assert api.post("/api/v1/users/", {"username": "pw1", "password": "Str0ng-Pass-99177", "role": "auditor"}, format="json").status_code == 201
    assert AuditLog.objects.filter(organization=org, action="settings.update").exists()


def test_audit_viewer_filters_and_isolation(org, org2, api, api2, cashier):
    api.post(BASE + "/roles/", {"code": "r1", "name": "R1", "base_role": "auditor"}, format="json")
    d = api.get(BASE + "/audit/?action=role.create").data
    assert d["count"] == 1 and d["results"][0]["user"] == "admin_a"
    assert api.get(BASE + "/audit/?user=nobody").data["count"] == 0
    assert api.get(BASE + "/audit/?from=2999-01-01").data["count"] == 0
    assert api.get(BASE + "/audit/?from=bad").status_code == 400
    assert api2.get(BASE + "/audit/?action=role.create").data["count"] == 0


def test_overview_counts(org, api, cashier):
    api.post(BASE + "/roles/", {"code": "r1", "name": "R1", "base_role": "auditor"}, format="json")
    api.put(BASE + "/permissions/", {"role": "cashier", "levels": {"billing": "read"}}, format="json")
    o = api.get(BASE + "/overview/").data
    assert o["custom_roles"] == 1 and o["roles_with_overrides"] == 1 and o["admins"] == 1 and o["users_active"] == 2
    assert len(o["modules"]) == 12
    m = api.get(BASE + "/permission-matrix/").data
    assert m["roles"]["cashier"]["billing"] == "read"
