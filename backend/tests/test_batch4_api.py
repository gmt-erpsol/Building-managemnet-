from decimal import Decimal

from apps.core.models import ModuleEntitlement, Role
from conftest import client_for, make_user, mk_lease, mk_tenant
from apps.leasing import services as ls

D = Decimal


def test_utilities_over_api(api, org, mall, vat):
    ls.activate_lease(mk_lease(org, mk_tenant(org), mall.unit))
    m = api.post("/api/v1/utilities/meters/", {"property": mall.property.id, "unit": mall.unit.id, "code": "W-1", "kind": "water", "uom": "m3",
                                               "rate_per_unit": "10"}, format="json")
    assert m.status_code == 201, m.data
    assert api.post("/api/v1/utilities/readings/", {"meter": m.data["id"], "date": "2026-01-31", "reading": "5"}, format="json").status_code == 201
    r = api.post("/api/v1/utilities/readings/", {"meter": m.data["id"], "date": "2026-02-28", "reading": "25"}, format="json")
    assert r.status_code == 201 and D(str(r.data["consumption"])) == D("20")
    assert api.post("/api/v1/utilities/readings/", {"meter": m.data["id"], "date": "2026-03-31", "reading": "1"}, format="json").status_code == 400
    assert len(api.get("/api/v1/utilities/charges/?unbilled=1").data["results"]) == 1
    b = api.post("/api/v1/utilities/bill/", {"as_of": "2026-03-01"}, format="json")
    assert b.status_code == 201 and b.data["created"] == 1
    pool = api.post("/api/v1/utilities/pools/", {"property": mall.property.id, "name": "Guards", "period_start": "2026-01-01", "period_end": "2026-01-31",
                                                 "total_cost": "900", "method": "area"}, format="json")
    assert pool.status_code == 201 and pool.data["status"] == "draft"
    assert api.post(f"/api/v1/utilities/pools/{pool.data['id']}/allocate/").status_code == 200
    assert api.patch(f"/api/v1/utilities/pools/{pool.data['id']}/", {"total_cost": "1"}, format="json").status_code == 400
    cashier = client_for(make_user(org, Role.CASHIER, "c1"))
    assert cashier.post("/api/v1/utilities/meters/", {"property": mall.property.id, "code": "Z"}, format="json").status_code == 403


def test_maintenance_over_api(api, org, mall):
    tech = make_user(org, Role.MAINTENANCE_TECHNICIAN, "tech2")
    wo = api.post("/api/v1/maintenance/work-orders/", {"property": mall.property.id, "unit": mall.unit.id, "title": "AC not cooling", "priority": "high"}, format="json")
    assert wo.status_code == 201 and wo.data["number"].startswith("WO-")
    i = wo.data["id"]
    cashier = client_for(make_user(org, Role.CASHIER, "c2"))
    assert cashier.post(f"/api/v1/maintenance/work-orders/{i}/assign/", {"user": tech.id}, format="json").status_code == 403
    assert api.post(f"/api/v1/maintenance/work-orders/{i}/assign/", {"user": tech.id}, format="json").data["status"] == "assigned"
    t = client_for(tech)
    assert t.post(f"/api/v1/maintenance/work-orders/{i}/start/").status_code == 200
    done = t.post(f"/api/v1/maintenance/work-orders/{i}/complete/", {"labor_cost": "100", "material_cost": "50", "date": "2026-03-05", "resolution": "Gas refilled"}, format="json")
    assert done.status_code == 200 and D(str(done.data["total_cost"])) == D("150")
    assert api.delete(f"/api/v1/maintenance/work-orders/{i}/").status_code == 400
    assert api.get("/api/v1/maintenance/technicians/").status_code == 200
    assert api.post("/api/v1/maintenance/preventive/", {"property": mall.property.id, "title": "Lift service", "every_days": 90, "next_due": "2026-03-01"}, format="json").status_code == 201
    assert api.post("/api/v1/maintenance/preventive/generate/", {"as_of": "2026-03-05"}, format="json").data["created"] == 1


def test_construction_over_api(api, org, mall):
    p = api.post("/api/v1/construction/projects/", {"code": "VE-2", "name": "Level 1", "property": mall.property.id, "building": mall.building.id,
                                                    "kind": "vertical_expansion", "budget": "50000"}, format="json")
    assert p.status_code == 201, p.data
    i = p.data["id"]
    assert api.post(f"/api/v1/construction/projects/{i}/cost/", {"date": "2026-03-01", "description": "x", "amount": "10"}, format="json").status_code == 400  # not started
    assert api.post(f"/api/v1/construction/projects/{i}/start/").status_code == 200
    c = api.post(f"/api/v1/construction/projects/{i}/cost/", {"date": "2026-03-01", "description": "Foundations", "amount": "30000", "retention_percent": "5"}, format="json")
    assert c.status_code == 201
    assert api.post(f"/api/v1/construction/projects/{i}/cost/", {"date": "2026-03-02", "description": "Too much", "amount": "30000"}, format="json").status_code == 400
    assert api.post(f"/api/v1/construction/projects/{i}/progress/", {"date": "2026-03-03", "percent": 100}, format="json").status_code == 201
    assert api.post(f"/api/v1/construction/projects/{i}/complete/").status_code == 200
    assert api.post(f"/api/v1/construction/projects/{i}/capitalize/", {"date": "2026-03-04"}, format="json").data["status"] == "capitalized"
    h = api.post(f"/api/v1/construction/projects/{i}/handover/", {"level": 1, "name": "First", "usage": "retail", "units": [{"code": "N1", "area_sqm": 40}]}, format="json")
    assert h.status_code == 201 and h.data["units"] == 1
    assert D(str(api.get(f"/api/v1/construction/projects/{i}/").data["summary"]["spent"])) == D("30000")
    site = client_for(make_user(org, Role.SITE_ENGINEER, "se1"))
    assert site.post("/api/v1/construction/projects/", {"code": "Q", "name": "q", "property": mall.property.id, "budget": "1"}, format="json").status_code == 403


def test_procurement_over_api(api, org):
    boss = client_for(make_user(org, Role.FINANCE_MANAGER, "fm2"))
    buyer = client_for(make_user(org, Role.PROCUREMENT_OFFICER, "buyer2"))
    store = client_for(make_user(org, Role.STOREKEEPER, "store1"))
    s = buyer.post("/api/v1/procurement/suppliers/", {"name": "Bole Supplies"}, format="json")
    it = buyer.post("/api/v1/procurement/items/", {"code": "BLB", "name": "Light bulb", "uom": "pcs"}, format="json")
    assert s.status_code == 201 and it.status_code == 201
    po = buyer.post("/api/v1/procurement/orders/", {"supplier": s.data["id"], "date": "2026-03-01", "lines": [{"item": it.data["id"], "qty": 50, "unit_price": "20"}]}, format="json")
    assert po.status_code == 201 and po.data["status"] == "draft"
    pid = po.data["id"]
    assert buyer.post(f"/api/v1/procurement/orders/{pid}/approve/").status_code in (400, 403)
    assert boss.post(f"/api/v1/procurement/orders/{pid}/approve/").status_code == 200
    line = po.data["lines"][0]["id"]
    assert store.post(f"/api/v1/procurement/orders/{pid}/receive/", {"date": "2026-03-02", "lines": [{"line": line, "qty": 50}]}, format="json").status_code == 201
    assert boss.get("/api/v1/procurement/reports/stock/").data["total_value"] == D("1000.00")
    bill = boss.post("/api/v1/procurement/bills/", {"supplier": s.data["id"], "po": pid, "date": "2026-03-03", "due_date": "2026-04-03", "amount": "1000", "supplier_ref": "B-77"}, format="json")
    assert bill.status_code == 201, bill.data
    assert boss.post(f"/api/v1/procurement/bills/{bill.data['id']}/pay/", {"amount": "1000", "method": "cash", "date": "2026-03-10"}, format="json").status_code == 201
    assert D(str(boss.get("/api/v1/procurement/reports/payables-aging/?as_of=2026-03-31").data["totals"]["total"])) == D("0")
    assert store.post(f"/api/v1/procurement/items/{it.data['id']}/issue/", {"qty": 5, "date": "2026-03-11", "reason": "Lobby"}, format="json").status_code == 200
    assert buyer.post(f"/api/v1/procurement/bills/{bill.data['id']}/pay/", {"amount": "1"}, format="json").status_code == 403


def test_penalties_and_sms_over_api(api, org, mall, vat):
    ls.activate_lease(mk_lease(org, mk_tenant(org, phone="0911222333"), mall.unit))
    api.post("/api/v1/billing/run/", {"as_of": "2026-01-05"}, format="json")
    assert api.post("/api/v1/billing/penalties/run/", {"as_of": "2026-03-01"}, format="json").data["policy"] is None
    pol = api.post("/api/v1/billing/penalty-policies/", {"name": "Late fee", "grace_days": 5, "percent_per_period": "2", "period_days": 30, "effective_from": "2026-01-01"}, format="json")
    assert pol.status_code == 201, pol.data
    r = api.post("/api/v1/billing/penalties/run/", {"as_of": "2026-03-01"}, format="json")
    assert r.status_code == 201 and r.data["penalties"] >= 1
    pen = api.get("/api/v1/billing/penalties/").data["results"][0]
    assert api.post(f"/api/v1/billing/penalties/{pen['id']}/waive/", {"reason": "Goodwill", "date": "2026-03-02"}, format="json").status_code == 200
    s = api.post("/api/v1/sms/messages/send/", {"to": "0911222333", "body": "Test"}, format="json")
    assert s.status_code == 201 and s.data["status"] == "sent"
    assert api.post("/api/v1/sms/messages/send/", {"to": "bad", "body": "x"}, format="json").status_code == 400
    assert api.post("/api/v1/sms/messages/reminders/", {"as_of": "2026-01-03"}, format="json").status_code == 201
    ModuleEntitlement.objects.filter(organization=org, module="sms").update(enabled=False)
    assert api.get("/api/v1/sms/messages/").status_code == 403


def test_new_modules_are_isolated_between_organizations(api, api2, org, mall):
    wo = api.post("/api/v1/maintenance/work-orders/", {"property": mall.property.id, "title": "x"}, format="json").data["id"]
    assert api2.get(f"/api/v1/maintenance/work-orders/{wo}/").status_code == 404
    assert api2.post("/api/v1/maintenance/work-orders/", {"property": mall.property.id, "title": "x"}, format="json").status_code == 400
    s = api.post("/api/v1/procurement/suppliers/", {"name": "Mine"}, format="json").data["id"]
    assert api2.get(f"/api/v1/procurement/suppliers/{s}/").status_code == 404
    assert api2.post("/api/v1/procurement/orders/", {"supplier": s, "date": "2026-03-01", "lines": [{"description": "x", "qty": 1, "unit_price": 1}]}, format="json").status_code == 400
