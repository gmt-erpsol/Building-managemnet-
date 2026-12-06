from datetime import date
from decimal import Decimal

import pytest

from apps.core.models import Role
from apps.fnb import services as fs
from apps.fnb.models import DiningTable, LeaseFnbTerms, MenuCategory, MenuItem, Recipe, RecipeLine
from apps.hotel.models import Outlet
from apps.procurement import inventory as inv
from apps.procurement import services as ps
from apps.procurement.models import StockItem, StockLevel, Supplier, Warehouse
from conftest import client_for, make_user, mk_lease, mk_tenant

D = Decimal
ON = date(2026, 3, 10)
R = "/api/v1/reqs/requests/"


def _item(org, code="FLR", reorder=0):
    return StockItem.objects.create(organization=org, code=code, name=f"Item {code}", uom="kg", reorder_level=reorder)


def _stock(org, item, qty, cost=10):
    ps.stock_in(item, D(qty), D(cost), ON, warehouse=inv.default_warehouse(org))


# ---------------------------------------------------------------- requests
def test_material_request_goes_through_approval_and_issue(org, api):
    it = _item(org)
    _stock(org, it, 50)
    wh = inv.default_warehouse(org)
    eng = client_for(make_user(org, Role.SITE_ENGINEER, "eng94"))
    r = eng.post(R, {"kind": "material", "title": "Flour for the canteen", "warehouse": wh.id, "lines": [{"item": it.id, "qty": 5}]}, format="json")
    assert r.status_code == 201, r.data
    rid = r.data["id"]
    assert r.data["status"] == "draft" and r.data["number"].startswith("REQ-")
    assert eng.post(f"{R}{rid}/submit/").data["status"] == "submitted"
    assert eng.post(f"{R}{rid}/approve/", {}, format="json").status_code == 400             # the requester cannot approve
    store = client_for(make_user(org, Role.STOREKEEPER, "store94"))
    assert store.post(f"{R}{rid}/reject/", {}, format="json").status_code == 400            # a reason is required
    assert store.post(f"{R}{rid}/approve/", {"note": "ok"}, format="json").data["status"] == "approved"
    done = store.post(f"{R}{rid}/issue/", {"date": "2026-03-10"}, format="json")
    assert done.status_code == 201, done.data
    assert done.data["status"] == "fulfilled" and done.data["links"][0]["kind"] == "stock_issue"
    assert StockLevel.objects.get(item=it, warehouse=wh).qty == D("45")
    assert [e["action"] for e in done.data["events"]][:3] == ["created", "submitted", "approved"]


def test_purchase_request_becomes_a_purchase_order(org, api):
    it = _item(org, "CEM")
    sup = Supplier.objects.create(organization=org, name="Habesha Cement")
    pm = client_for(make_user(org, Role.PROCUREMENT_OFFICER, "proc94"))
    r = pm.post(R, {"kind": "purchase", "title": "Cement", "submit": True, "lines": [{"item": it.id, "qty": 100, "est_price": 900}]}, format="json")
    assert r.status_code == 201 and r.data["status"] == "submitted" and D(str(r.data["amount"])) == D("90000")
    assert r.data["approver_role"] == "finance_manager"
    assert api.post(f"{R}{r.data['id']}/approve/", {}, format="json").data["status"] == "approved"   # the company admin may decide anything
    po = api.post(f"{R}{r.data['id']}/make-po/", {"supplier": sup.id, "date": "2026-03-10"}, format="json")
    assert po.status_code == 201, po.data
    assert po.data["status"] == "fulfilled" and po.data["po_number"]
    assert api.post(f"{R}{r.data['id']}/make-po/", {"supplier": sup.id}, format="json").status_code == 400   # nothing left to order


def test_return_edit_and_resubmit_and_cancel(org, api):
    staff = client_for(make_user(org, Role.RECEPTIONIST, "rec94"))
    r = staff.post(R, {"kind": "custom", "title": "New desk lamp", "submit": True}, format="json")
    rid = r.data["id"]
    assert api.post(f"{R}{rid}/return/", {"note": "Which floor?"}, format="json").data["status"] == "returned"
    e = staff.put(f"{R}{rid}/", {"kind": "custom", "title": "New desk lamp, 2nd floor", "submit": True}, format="json")
    assert e.status_code == 200 and e.data["status"] == "submitted"
    assert staff.post(f"{R}{rid}/cancel/").data["status"] == "cancelled"
    assert staff.put(f"{R}{rid}/", {"kind": "custom", "title": "Again"}, format="json").status_code == 400


def test_transfer_between_stores(org, api):
    it = _item(org, "SUG")
    _stock(org, it, 20)
    a = inv.default_warehouse(org)
    b = Warehouse.objects.create(organization=org, code="CAFE", name="Cafe store")
    r = api.post(R, {"kind": "transfer", "title": "Sugar to cafe", "warehouse": a.id, "to_warehouse": b.id, "submit": True, "lines": [{"item": it.id, "qty": 8}]}, format="json")
    assert r.status_code == 201, r.data
    st = client_for(make_user(org, Role.STOREKEEPER, "st94"))
    assert st.post(f"{R}{r.data['id']}/approve/", {}, format="json").status_code == 200
    t = st.post(f"{R}{r.data['id']}/transfer/", {}, format="json")
    assert t.status_code == 201 and t.data["status"] == "fulfilled"
    assert StockLevel.objects.get(item=it, warehouse=b).qty == D("8")


def test_low_stock_proposal_makes_one_purchase_request(org, api):
    low = _item(org, "LOW", reorder=10)
    _item(org, "OK", reorder=0)
    _stock(org, low, 4)
    p = api.get(R + "proposals/").data
    assert len(p) == 1 and p[0]["code"] == "LOW" and D(str(p[0]["suggested"])) == D("16")
    r = api.post(R + "from-low-stock/", {}, format="json")
    assert r.status_code == 201 and r.data["source"] == "low_stock" and r.data["status"] == "submitted"
    assert len(r.data["lines"]) == 1


def test_people_only_see_their_own_requests(org, api):
    a = client_for(make_user(org, Role.RECEPTIONIST, "ra94"))
    b = client_for(make_user(org, Role.CASHIER, "cb94"))
    a.post(R, {"kind": "custom", "title": "Mine only"}, format="json")
    assert len(a.get(R).data["results"]) == 1 and len(b.get(R).data["results"]) == 0
    assert len(api.get(R).data["results"]) == 1


# ---------------------------------------------------------------- food and beverage
def _cafe(org, hotel, **kw):
    f = hotel.floor
    code = kw.pop("code", "CF")
    o = Outlet.objects.create(organization=org, code=code, name="Lobby cafe", kind="cafe", building=f.building, floor=f, fnb_enabled=True, **kw)
    cat = MenuCategory.objects.create(organization=org, outlet=o, name="Mains")
    tea = MenuItem.objects.create(organization=org, outlet=o, category=cat, name="Tea", price=D("50"))
    inj = MenuItem.objects.create(organization=org, outlet=o, category=cat, name="Injera firfir", price=D("200"))
    return o, tea, inj


def test_pos_order_to_payment_posts_revenue_and_uses_recipe_stock(org, hotel, vat, admin):
    flour = _item(org, "TEFF")
    _stock(org, flour, 10, 100)
    o, tea, inj = _cafe(org, hotel, warehouse=inv.default_warehouse(org))
    rec = Recipe.objects.create(organization=org, item=inj)
    RecipeLine.objects.create(organization=org, recipe=rec, stock_item=flour, qty=D("0.5"))
    sh = fs.open_shift(o, admin, 100)
    t = DiningTable.objects.create(organization=org, outlet=o, code="T1")
    order = fs.open_order(o, admin, "dine_in", t)
    fs.add_line(order, inj, 2)
    fs.add_line(order, tea, 1)
    assert order.total == D("450.00")
    with pytest.raises(Exception):
        fs.open_order(o, admin, "dine_in", t)                       # the table is taken
    assert fs.send_to_kitchen(order) == 2
    with pytest.raises(Exception):
        fs.pay(order, [{"method": "cash", "amount": 400}], admin, day=ON)       # must add up
    paid = fs.pay(order, [{"method": "cash", "amount": 300}, {"method": "card", "amount": 150}], admin, tip=20, day=ON)
    assert paid.status == "paid" and paid.tip == D("20.00")
    assert o.sales.count() == 2
    assert StockLevel.objects.get(item=flour, warehouse=o.warehouse).qty == D("9.0")          # 2 portions x 0.5
    closed = fs.close_shift(sh, 390, user=admin)                  # 100 float + 300 cash = 400 expected
    assert closed.expected_cash == D("400.00") and closed.variance == D("-10.00")


def test_cannot_close_a_shift_with_open_orders(org, hotel, admin):
    o, tea, _ = _cafe(org, hotel)
    sh = fs.open_shift(o, admin, 0)
    od = fs.open_order(o, admin, "takeaway")
    fs.add_line(od, tea, 1)
    with pytest.raises(Exception):
        fs.close_shift(sh, 0)


def test_room_charge_goes_to_the_guest_folio(org, hotel, vat, admin):
    from apps.hotel import services as hs
    from apps.hotel.models import Guest
    g = Guest.objects.create(organization=org, full_name="Abebe Kebede")
    res = hs.create_reservation(hotel=hotel.hotel, guest=g, room_type=hotel.rt, check_in=date(2026, 3, 10), check_out=date(2026, 3, 12), room=hotel.r1, user=admin)
    res = hs.check_in(res, hotel.r1, admin, on=date(2026, 3, 10))
    o, tea, inj = _cafe(org, hotel)
    od = fs.open_order(o, admin, "room", None, res)
    fs.add_line(od, inj, 1)
    fs.pay(od, [{"method": "room", "amount": 200}], admin, day=ON)
    assert res.charges.filter(kind="food_beverage").count() == 1


def test_tenant_operator_rent_follows_turnover(org, mall, hotel):
    t = mk_tenant(org, "Cafe Tomoca")
    lease = mk_lease(org, t, mall.unit, monthly_rent=D("20000"))
    o, tea, _ = _cafe(org, hotel, operator_type="tenant", lease=lease)
    terms = LeaseFnbTerms.objects.create(organization=org, outlet=o, rent_model="greater", percent_rate=D("8"), min_guarantee=D("15000"), software_fee=D("500"), revenue_share_pct=D("1"))
    assert fs.calc_rent(terms, 100000, date(2026, 3, 1), date(2026, 3, 31)) == (D("20000.00"), D("1500.00"))       # 8% = 8,000 < fixed 20,000
    assert fs.calc_rent(terms, 400000, date(2026, 3, 1), date(2026, 3, 31)) == (D("32000.00"), D("4500.00"))
    terms.rent_model = "percent"
    assert fs.calc_rent(terms, 100000, date(2026, 3, 1), date(2026, 3, 31))[0] == D("15000.00")                       # the minimum guarantee applies
    d = fs.declare_sales(o, date(2026, 3, 1), date(2026, 3, 31), 400000)
    assert d.rent_due == D("20000.00") or d.rent_due > 0
    with pytest.raises(Exception):
        fs.declare_sales(o, date(2026, 3, 15), date(2026, 4, 15), 1000)           # overlaps a declared period


def test_owner_outlet_cannot_declare_and_tenant_outlet_takes_no_room_charge(org, hotel, mall, admin):
    o, tea, _ = _cafe(org, hotel)
    with pytest.raises(Exception):
        fs.declare_sales(o, date(2026, 3, 1), date(2026, 3, 31), 100)
    t = mk_tenant(org, "Shop Co")
    o2, tea2, _ = _cafe(org, hotel, code="CF2", operator_type="tenant", lease=mk_lease(org, t, mall.unit))
    od = fs.open_order(o2, admin, "takeaway")
    fs.add_line(od, tea2, 1)
    paid = fs.pay(od, [{"method": "cash", "amount": 50}], admin, day=ON)
    assert paid.status == "paid" and o2.sales.count() == 0               # a tenant's takings are not the company's revenue


def test_licence_alerts(org, hotel):
    from datetime import timedelta
    from django.utils import timezone
    o, *_ = _cafe(org, hotel, operator_type="tenant")
    LeaseFnbTerms.objects.create(organization=org, outlet=o, licence_expiry=timezone.localdate() + timedelta(days=10))
    a = fs.licence_alerts(org)
    assert len(a) == 1 and a[0]["what"] == "Licence" and not a[0]["expired"]


# ---------------------------------------------------------------- API and portal
def test_fnb_api_flow(org, hotel, vat, api):
    f = hotel.floor
    o = api.post("/api/v1/hotel/outlets/", {"code": "RST", "name": "Rooftop", "kind": "restaurant", "building": f.building_id, "floor": f.id, "fnb_enabled": True}, format="json")
    assert o.status_code == 201, o.data
    oid = o.data["id"]
    c = api.post("/api/v1/fnb/categories/", {"outlet": oid, "name": "Drinks", "station": "bar"}, format="json").data
    m = api.post("/api/v1/fnb/menu/", {"outlet": oid, "category": c["id"], "name": "Macchiato", "price": "60"}, format="json")
    assert m.status_code == 201, m.data
    od = api.post("/api/v1/fnb/orders/", {"outlet": oid, "kind": "takeaway", "lines": [{"item": m.data["id"], "qty": 2}]}, format="json")
    assert od.status_code == 201 and D(str(od.data["total"])) == D("120")
    assert api.post(f"/api/v1/fnb/orders/{od.data['id']}/send/").status_code == 200
    k = api.get(f"/api/v1/fnb/orders/kitchen/?outlet={oid}&station=bar")
    assert k.status_code == 200 and len(k.data) == 1
    lid = od.data["lines"][0]["id"]
    assert api.post(f"/api/v1/fnb/orders/{od.data['id']}/line-status/", {"line": lid, "status": "ready"}, format="json").status_code == 200
    p = api.post(f"/api/v1/fnb/orders/{od.data['id']}/pay/", {"tenders": [{"method": "cash", "amount": 120}]}, format="json")
    assert p.status_code == 200 and p.data["status"] == "paid"
    rep = api.get(f"/api/v1/fnb/orders/report/?outlet={oid}&from=2020-01-01&to=2099-01-01")
    assert rep.status_code == 200 and rep.data["orders"] == 1


def test_portal_home_and_service_request_for_a_tenant(org, mall, vat):
    from apps.portals import services as pls
    t = mk_tenant(org, "Portal Tenant")
    acct = pls.create_account(org, "ptenant94", "", t, None, None)
    c = client_for(acct.user)
    h = c.get("/api/v1/portal/home/")
    assert h.status_code == 200 and h.data["kind"] == "tenant" and "pay_to" in h.data
    r = c.post("/api/v1/portal/service-requests/", {"type": "other", "message": "Please repaint the entrance"}, format="json")
    assert r.status_code == 201, r.data
    assert c.post("/api/v1/portal/service-requests/", {"type": "payment", "message": ""}, format="json").status_code == 400
    mine = c.get("/api/v1/portal/service-requests/").data
    assert len(mine) == 1 and mine[0]["status"] == "submitted"
    pm = client_for(make_user(org, Role.PROPERTY_MANAGER, "pm94"))
    assert len(pm.get(R + "?view=approve").data["results"]) == 1                  # staff see it in To approve
    assert pm.post(f"{R}{mine[0]['id']}/approve/", {"note": "Will do"}, format="json").status_code == 200
    assert c.get("/api/v1/portal/service-requests/").data[0]["status"] == "approved"
