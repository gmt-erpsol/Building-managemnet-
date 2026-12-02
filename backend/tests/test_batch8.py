from datetime import date, timedelta
from decimal import Decimal

import pytest

from apps.billing import services as bill
from apps.construction import services as cs
from apps.construction.models import Project
from apps.core.exceptions import DomainError
from apps.core.models import Role
from conftest import client_for, make_user, mk_lease, mk_tenant

D = Decimal
TODAY = date.today()


def post(c, url, body=None):
    return c.post(url, body or {}, format="json")


@pytest.fixture
def project(org, mall):
    return cs.start_project(Project.objects.create(organization=org, code="P8", name="Tower", property=mall.property, building=mall.building,
                                                   budget=D("100000"), start_date=TODAY - timedelta(days=30), planned_end=TODAY + timedelta(days=60)))


# ---------------- construction planning ----------------
def test_work_packages_and_milestones(project):
    wp = cs.add_package(project, "Foundations", TODAY - timedelta(days=30), TODAY - timedelta(days=5), "Abebe Builders")
    cs.set_package_progress(project, wp.id, 60)
    m = cs.add_milestone(project, "Roof on", TODAY - timedelta(days=2))
    t = cs.timeline(project)
    assert t["packages"][0]["late"] is True and t["packages"][0]["percent"] == 60
    assert t["milestones"][0]["late"] is True
    assert any("work package" in a for a in t["alerts"]) and any("milestone" in a for a in t["alerts"])
    cs.achieve_milestone(project, m.id, TODAY)
    assert cs.timeline(project)["milestones"][0]["late"] is False
    with pytest.raises(DomainError, match="already"):
        cs.achieve_milestone(project, m.id, TODAY)


def test_package_validation(project):
    with pytest.raises(DomainError):
        cs.add_package(project, "x", TODAY, TODAY - timedelta(days=1))
    with pytest.raises(DomainError):
        cs.add_package(project, " ", TODAY, TODAY)
    wp = cs.add_package(project, "ok", TODAY, TODAY)
    for bad in (-1, 101):
        with pytest.raises(DomainError):
            cs.set_package_progress(project, wp.id, bad)
    with pytest.raises(DomainError):
        cs.set_package_progress(project, 999999, 10)
    with pytest.raises(DomainError):
        cs.add_milestone(project, "", TODAY)


def test_timeline_costs_by_supplier(org, project):
    cs.record_cost(project, TODAY, "Steel", 20000, category="materials", supplier="Steel Co", settled_by="bank")
    cs.record_cost(project, TODAY, "More steel", 5000, category="materials", supplier="Steel Co", settled_by="bank")
    t = cs.timeline(project)
    assert t["by_supplier"][0] == {"supplier": "Steel Co", "amount": D("25000.00")}
    assert t["summary"]["by_category"]["materials"] == D("25000.00")


def test_planning_over_api_and_roles(api, org, project):
    pid = project.id
    r = post(api, f"/api/v1/construction/projects/{pid}/add-package/", {"name": "Frame", "start_date": str(TODAY), "end_date": str(TODAY + timedelta(days=20)), "contractor": "X"})
    assert r.status_code == 201
    assert post(api, f"/api/v1/construction/projects/{pid}/package-progress/", {"package": r.data["id"], "percent": 40}).status_code == 200
    assert post(api, f"/api/v1/construction/projects/{pid}/add-package/", {"name": "bad"}).status_code == 400  # dates required
    ms = post(api, f"/api/v1/construction/projects/{pid}/add-milestone/", {"name": "Slab", "due_date": str(TODAY + timedelta(days=10))})
    assert ms.status_code == 201
    assert post(api, f"/api/v1/construction/projects/{pid}/achieve-milestone/", {"milestone": ms.data["id"]}).status_code == 200
    t = api.get(f"/api/v1/construction/projects/{pid}/timeline/").data
    assert len(t["packages"]) == 1 and t["packages"][0]["percent"] == 40 and t["milestones"][0]["achieved_on"]
    cashier = client_for(make_user(org, Role.CASHIER, "cash88"))
    assert post(cashier, f"/api/v1/construction/projects/{pid}/add-milestone/", {"name": "n", "due_date": str(TODAY)}).status_code == 403


# ---------------- insights ----------------
def test_insights_collection_and_receivables(api, org, tenant):
    inv = bill.create_invoice(org=org, tenant=tenant, issue_date=TODAY, due_date=TODAY, lines=[{"description": "Rent", "amount": "1000", "account_key": "rental_income"}], vat=False)
    bill.record_payment(org=org, tenant=tenant, amount="400", method="cash", date=TODAY, invoice=inv)
    r = api.get("/api/v1/dashboard/insights/").data
    rec = r["receivables"]
    assert D(str(rec["billed"])) == D("1000") and D(str(rec["collected"])) == D("400") and rec["collection_rate"] == 40.0
    assert D(str(rec["outstanding"])) == D("600")
    assert r["collection_trend"][-1]["month"] == TODAY.strftime("%Y-%m")
    assert D(str(r["collection_trend"][-1]["billed"])) == D("1000")


def test_insights_by_property_and_profit(api, org, mall):
    r = api.get("/api/v1/dashboard/insights/").data
    row = next(x for x in r["by_property"] if x["id"] == mall.property.id)
    assert row["units"] >= 2 and "revenue" in row and "net" in row
    assert "profit" in r and "expense_mix" in r


def test_insights_expiring_leases_and_filters(api, org, tenant, mall):
    from apps.leasing.services import activate_lease
    activate_lease(mk_lease(org, tenant, mall.unit, end_date=TODAY + timedelta(days=30), start_date=TODAY - timedelta(days=300), rent_commencement_date=TODAY - timedelta(days=300)))
    r = api.get(f"/api/v1/dashboard/insights/?property={mall.property.id}").data
    assert len(r["expiring_leases"]) == 1 and r["expiring_leases"][0]["days"] == 30
    assert api.get("/api/v1/dashboard/insights/?property=99999").status_code == 400
    assert api.get("/api/v1/dashboard/insights/?start=2026-05-01&end=2026-01-01").status_code == 400
    assert api.get("/api/v1/dashboard/insights/?start=nonsense").status_code == 400


def test_insights_approvals_and_milestones(api, org, project):
    mk_tenant(org, name="Pending Co", approved=False)
    cs.add_milestone(project, "Overdue one", TODAY - timedelta(days=3))
    r = api.get("/api/v1/dashboard/insights/").data
    assert r["approvals"]["tenants_pending"] == 1
    assert r["milestones"][0]["late"] is True and r["milestones"][0]["project"] == "P8"


def test_insights_are_org_scoped(api2, org, tenant):
    bill.create_invoice(org=org, tenant=tenant, issue_date=TODAY, due_date=TODAY, lines=[{"description": "Rent", "amount": "1000", "account_key": "rental_income"}], vat=False)
    r = api2.get("/api/v1/dashboard/insights/").data
    assert D(str(r["receivables"]["billed"])) == 0 and r["by_property"] == []


# ---------------- notifications ----------------
def test_notifications_reflect_real_state(api, org, tenant):
    assert api.get("/api/v1/notifications/").data["total"] == 0
    bill.create_invoice(org=org, tenant=tenant, issue_date=TODAY - timedelta(days=40), due_date=TODAY - timedelta(days=10),
                        lines=[{"description": "Rent", "amount": "1000", "account_key": "rental_income"}], vat=False)
    mk_tenant(org, name="Waiting Ltd", approved=False)
    items = {i["id"]: i for i in api.get("/api/v1/notifications/").data["items"]}
    assert items["overdue_invoices"]["count"] == 1 and items["overdue_invoices"]["severity"] == "high"
    assert items["tenants_pending"]["count"] == 1


def test_notifications_need_staff_login(org):
    from rest_framework.test import APIClient
    assert APIClient().get("/api/v1/notifications/").status_code in (401, 403)
    portal = make_user(org, Role.TENANT, "portal88")
    assert client_for(portal).get("/api/v1/notifications/").status_code == 403
