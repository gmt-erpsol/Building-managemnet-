from datetime import date
from decimal import Decimal

from apps.core.models import ModuleEntitlement, Role
from conftest import client_for, make_user


def test_lease_to_cash_flow_over_the_api(api, org, mall, vat):
    t = api.post("/api/v1/leasing/tenants/", {"legal_name": "Selam Shoes", "kind": "private_company", "tin": "0012345678"}, format="json")
    assert t.status_code == 201 and t.data["status"] == "pending"
    body = {"tenant": t.data["id"], "unit": mall.unit.id, "start_date": "2026-01-01", "end_date": "2026-12-31",
            "rent_commencement_date": "2026-01-01", "monthly_rent": "10000", "service_charge": "500", "escalation_months": 0}
    l = api.post("/api/v1/leasing/leases/", body, format="json")
    assert l.status_code == 201 and l.data["contract_no"].startswith("LS-2026-")
    assert api.post(f"/api/v1/leasing/leases/{l.data['id']}/activate/").status_code == 400  # tenant not approved yet
    assert api.post(f"/api/v1/leasing/tenants/{t.data['id']}/approve/").status_code == 200
    assert api.post(f"/api/v1/leasing/leases/{l.data['id']}/activate/").status_code == 200
    assert len(api.get(f"/api/v1/leasing/leases/{l.data['id']}/schedule/").data) == 12
    run = api.post("/api/v1/billing/run/", {"as_of": "2026-01-05"}, format="json")
    assert run.status_code == 201 and run.data["created"] == 1
    inv = api.get("/api/v1/billing/invoices/").data["results"][0]
    assert inv["total"] == "12075.00"
    pay = api.post("/api/v1/billing/payments/", {"tenant": t.data["id"], "amount": "5000", "method": "telebirr",
                                                  "reference": "TB1", "date": "2026-01-06"}, format="json")
    assert pay.status_code == 201 and pay.data["number"].startswith("RCP-")
    dup = api.post("/api/v1/billing/payments/", {"tenant": t.data["id"], "amount": "5000", "method": "telebirr",
                                                  "reference": "TB1", "date": "2026-01-06"}, format="json")
    assert dup.status_code == 400
    st = api.get(f"/api/v1/billing/statement/?tenant={t.data['id']}").data
    assert Decimal(str(st["closing_balance"])) == Decimal("7075.00")
    assert Decimal(str(api.get("/api/v1/billing/aging/?as_of=2026-03-01").data["totals"]["total"])) == Decimal("7075.00")
    assert api.get("/api/v1/accounting/reports/trial-balance/").data["balanced"] is True


def test_hotel_flow_over_the_api(api, org, hotel):
    h = hotel.hotel.id
    av = api.get(f"/api/v1/hotel/availability/?hotel={h}&check_in=2026-03-10&check_out=2026-03-12").data
    assert av[0]["available"] == 2
    r = api.post("/api/v1/hotel/reservations/", {"hotel": h, "room_type": hotel.rt.id, "check_in": "2026-03-10",
                                                 "check_out": "2026-03-12", "guest_data": {"full_name": "Abebe Kebede", "phone": "0911000000"}},
                 format="json")
    assert r.status_code == 201, r.data
    rid = r.data["id"]
    ci = api.post(f"/api/v1/hotel/reservations/{rid}/check-in/", {"date": "2026-03-10"}, format="json")
    assert ci.status_code == 200 and ci.data["status"] == "checked_in"
    assert api.post("/api/v1/hotel/night-audit/", {"hotel": h, "date": "2026-03-10"}, format="json").data["rooms_charged"] == 1
    assert api.post(f"/api/v1/hotel/reservations/{rid}/check-out/", {"date": "2026-03-11"}, format="json").status_code == 400
    assert api.post(f"/api/v1/hotel/reservations/{rid}/payment/", {"amount": "2300", "method": "cash", "date": "2026-03-11"}, format="json").status_code == 200
    assert api.post(f"/api/v1/hotel/reservations/{rid}/check-out/", {"date": "2026-03-11"}, format="json").status_code == 200
    assert api.get(f"/api/v1/hotel/stats/?hotel={h}&start=2026-03-10&end=2026-03-12").data["room_nights_sold"] == 1
    assert api.delete(f"/api/v1/hotel/reservations/{rid}/").status_code == 400  # never deleted
    assert api.get(f"/api/v1/hotel/rooms/map/?hotel={h}").status_code == 200


def test_roles_and_licensing_on_new_modules(org, mall, hotel):
    cashier = client_for(make_user(org, Role.CASHIER, "cash1"))
    assert cashier.post("/api/v1/leasing/tenants/", {"legal_name": "X"}, format="json").status_code == 403
    assert cashier.get("/api/v1/billing/invoices/").status_code == 200
    recep = client_for(make_user(org, Role.RECEPTIONIST, "rec1"))
    assert recep.post("/api/v1/hotel/hotels/", {"property": 1, "code": "Z", "name": "Z"}, format="json").status_code == 403
    assert recep.get("/api/v1/hotel/reservations/").status_code == 200
    ModuleEntitlement.objects.filter(organization=org, module="hotel").update(enabled=False)
    assert recep.get("/api/v1/hotel/reservations/").status_code == 403
    ModuleEntitlement.objects.filter(organization=org, module="leasing").update(enabled=False)
    assert cashier.get("/api/v1/leasing/tenants/").status_code == 403


def test_other_organization_cannot_touch_these_records(api, api2, org, mall, hotel, vat):
    t = api.post("/api/v1/leasing/tenants/", {"legal_name": "Mine"}, format="json").data["id"]
    assert api2.get(f"/api/v1/leasing/tenants/{t}/").status_code == 404
    assert api2.post(f"/api/v1/leasing/tenants/{t}/approve/").status_code == 404
    assert api2.post("/api/v1/leasing/leases/", {"tenant": t, "unit": mall.unit.id, "start_date": "2026-01-01",
                     "end_date": "2026-12-31", "rent_commencement_date": "2026-01-01", "monthly_rent": "1"}, format="json").status_code == 400
    assert api2.post("/api/v1/billing/payments/", {"tenant": t, "amount": "5"}, format="json").status_code == 400
    assert api2.get("/api/v1/hotel/reservations/").data["count"] == 0
    assert api2.get(f"/api/v1/hotel/rooms/map/?hotel={hotel.hotel.id}").data == []
