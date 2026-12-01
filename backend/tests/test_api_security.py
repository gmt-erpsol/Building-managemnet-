import pytest

from apps.core.models import ModuleEntitlement, Role
from conftest import client_for, make_user


def mk_property(api, code="M1"):
    r = api.post("/api/v1/properties/", {"code": code, "name": "Mall", "kind": "mall"}, format="json")
    assert r.status_code == 201, r.data
    return r.data["id"]


def test_unauthenticated_rejected(db):
    from rest_framework.test import APIClient
    assert APIClient().get("/api/v1/properties/").status_code == 401


def test_orgs_cannot_see_each_others_records(api, api2):
    pid = mk_property(api)
    assert api.get("/api/v1/properties/").data["count"] == 1
    assert api2.get("/api/v1/properties/").data["count"] == 0
    assert api2.get(f"/api/v1/properties/{pid}/").status_code == 404
    assert api2.delete(f"/api/v1/properties/{pid}/").status_code == 404


def test_cannot_attach_child_to_other_orgs_parent(api, api2):
    pid = mk_property(api)
    r = api2.post("/api/v1/buildings/", {"property": pid, "code": "A", "name": "Hack"}, format="json")
    assert r.status_code == 400


def test_client_cannot_choose_organization(api, org2):
    r = api.post("/api/v1/properties/", {"code": "X", "name": "X", "organization": org2.id}, format="json")
    assert r.status_code == 201
    from apps.properties.models import Property
    assert Property.objects.get(pk=r.data["id"]).organization.slug == "alpha"


def test_disabled_module_blocked_at_api(api, org):
    ModuleEntitlement.objects.filter(organization=org, module="properties").update(enabled=False)
    assert api.get("/api/v1/properties/").status_code == 403


def test_expired_module_blocked(api, org):
    from datetime import date, timedelta
    ModuleEntitlement.objects.filter(organization=org, module="accounting").update(
        valid_until=date.today() - timedelta(days=1))
    assert api.get("/api/v1/accounting/accounts/").status_code == 403


def test_auditor_is_read_only(org, api):
    mk_property(api)
    auditor = client_for(make_user(org, Role.AUDITOR, "aud"))
    assert auditor.get("/api/v1/properties/").status_code == 200
    r = auditor.post("/api/v1/properties/", {"code": "Z", "name": "Z"}, format="json")
    assert r.status_code == 403


def test_portal_roles_cannot_use_staff_api(org):
    tenant = client_for(make_user(org, Role.TENANT, "ten"))
    assert tenant.get("/api/v1/properties/").status_code == 403


def test_cashier_cannot_post_journals(org):
    cashier = client_for(make_user(org, Role.CASHIER, "cash"))
    r = cashier.post("/api/v1/accounting/journals/", {"date": "2026-03-15", "lines": []}, format="json")
    assert r.status_code == 403


def test_me_endpoint_persists_theme_and_language(api):
    r = api.patch("/api/v1/me/", {"theme": "white_light", "language": "am"}, format="json")
    assert r.status_code == 200
    me = api.get("/api/v1/me/").data
    assert me["theme"] == "white_light" and me["language"] == "am" and "accounting" in me["modules"]


def test_journal_api_create_post_reverse_and_reports(api):
    accts = {a["code"]: a["id"] for a in api.get("/api/v1/accounting/accounts/?page_size=100").data["results"]}
    body = {"date": "2026-03-15", "memo": "Rent", "lines": [
        {"account": accts["1110"], "debit": "1000.00"}, {"account": accts["4000"], "credit": "1000.00"}]}
    j = api.post("/api/v1/accounting/journals/", body, format="json")
    assert j.status_code == 201, j.data
    assert j.data["status"] == "draft"
    p = api.post(f"/api/v1/accounting/journals/{j.data['id']}/post/")
    assert p.status_code == 200 and p.data["status"] == "posted"
    tb = api.get("/api/v1/accounting/reports/trial-balance/").data
    assert tb["balanced"] and str(tb["total_debit"]) == "1000.00"
    assert api.delete(f"/api/v1/accounting/journals/{j.data['id']}/").status_code == 400
    r = api.post(f"/api/v1/accounting/journals/{j.data['id']}/reverse/", {"date": "2026-03-16"}, format="json")
    assert r.status_code == 201


def test_unbalanced_journal_rejected_via_api(api):
    accts = {a["code"]: a["id"] for a in api.get("/api/v1/accounting/accounts/?page_size=100").data["results"]}
    body = {"date": "2026-03-15", "lines": [{"account": accts["1110"], "debit": "10"},
                                            {"account": accts["4000"], "credit": "9"}]}
    j = api.post("/api/v1/accounting/journals/", body, format="json")
    assert api.post(f"/api/v1/accounting/journals/{j.data['id']}/post/").status_code == 400


def test_journal_lines_cannot_reference_other_orgs_accounts(api, org2):
    from apps.accounting.models import Account
    foreign = Account.objects.get(organization=org2, code="1000").id
    own = api.get("/api/v1/accounting/accounts/").data["results"][0]["id"]
    r = api.post("/api/v1/accounting/journals/", {"date": "2026-03-15", "lines": [
        {"account": foreign, "debit": "5"}, {"account": own, "credit": "5"}]}, format="json")
    assert r.status_code == 400
