"""Batch 74: exact room at booking, extend stay, several bank accounts, HR units."""
from datetime import date, timedelta
from decimal import Decimal as D

from apps.accounting.models import Account, BankAccount
from apps.core.models import Role
from apps.hotel.models import FolioPayment, Guest
from apps.hr import services as hr
from conftest import client_for, make_user

T = date.today()


def _res(api, hotel, guest, **kw):
    body = {"hotel": hotel.hotel.id, "room_type": hotel.rt.id, "guest": guest.id, "check_in": str(T), "check_out": str(T + timedelta(days=2)), "adults": 1} | kw
    return api.post("/api/v1/hotel/reservations/", body, format="json")


# ------------------------------------------------------------------ exact room
def test_exact_room_is_optional_and_carried_to_check_in(org, api, hotel):
    g = Guest.objects.create(organization=org, full_name="Room Pick")
    open_one = _res(api, hotel, g)
    assert open_one.status_code == 201 and open_one.data["room"] is None                      # no room chosen: still fine
    picked = _res(api, hotel, g, room=hotel.r2.id)
    assert picked.status_code == 201 and picked.data["room_number"] == "302"
    assert _res(api, hotel, g, room=hotel.r2.id).status_code == 400                           # the same room cannot be booked twice for the dates
    free = api.get(f"/api/v1/hotel/rooms/free/?hotel={hotel.hotel.id}&room_type={hotel.rt.id}&check_in={T}&check_out={T + timedelta(days=2)}").data
    assert [r["number"] for r in free] == ["301"]
    # check-in keeps the booked room, or the desk may change it
    ok = api.post(f"/api/v1/hotel/reservations/{picked.data['id']}/check-in/", {"date": str(T)}, format="json")
    assert ok.status_code == 200 and ok.data["room_number"] == "302"
    ch = api.post(f"/api/v1/hotel/reservations/{open_one.data['id']}/check-in/", {"room": hotel.r1.id, "date": str(T)}, format="json")
    assert ch.status_code == 200 and ch.data["room_number"] == "301"


def test_booking_a_room_that_cannot_be_sold_is_refused(org, api, hotel):
    hotel.r1.status = "maintenance"
    hotel.r1.save()
    g = Guest.objects.create(organization=org, full_name="Nope")
    assert _res(api, hotel, g, room=hotel.r1.id).status_code == 400


# ------------------------------------------------------------------ extend stay
def test_extend_stay_keeps_the_room_and_stops_at_the_next_booking(org, api, hotel):
    g = Guest.objects.create(organization=org, full_name="Stay Longer")
    r = _res(api, hotel, g, room=hotel.r1.id, check_out=str(T + timedelta(days=1))).data
    api.post(f"/api/v1/hotel/reservations/{r['id']}/check-in/", {"date": str(T)}, format="json")
    nxt = _res(api, hotel, g, room=hotel.r1.id, check_in=str(T + timedelta(days=3)), check_out=str(T + timedelta(days=4)))
    assert nxt.status_code == 201, nxt.data
    e = api.post(f"/api/v1/hotel/reservations/{r['id']}/extend/", {"check_out": str(T + timedelta(days=3))}, format="json")
    assert e.status_code == 200 and e.data["nights"] == 3 and e.data["room_number"] == "301"
    assert api.post(f"/api/v1/hotel/reservations/{r['id']}/extend/", {"check_out": str(T + timedelta(days=5))}, format="json").status_code == 400   # next guest arrives day 3
    assert api.post(f"/api/v1/hotel/reservations/{r['id']}/extend/", {"check_out": str(T)}, format="json").status_code == 400                  # must be later
    assert api.post(f"/api/v1/hotel/reservations/{r['id']}/extend/", {}, format="json").status_code == 400


def test_extend_needs_front_desk_role(org, api, hotel):
    g = Guest.objects.create(organization=org, full_name="Role")
    r = _res(api, hotel, g).data
    cashier = client_for(make_user(org, Role.CASHIER, "cash_x"))
    assert cashier.post(f"/api/v1/hotel/reservations/{r['id']}/extend/", {"check_out": str(T + timedelta(days=5))}, format="json").status_code == 403


# ------------------------------------------------------------------ bank accounts
def test_payment_goes_to_the_chosen_bank_account_or_the_default(org, api, hotel):
    a1 = Account.objects.create(organization=org, code="9121", name="CBE", type="asset")
    a2 = Account.objects.create(organization=org, code="9122", name="Awash", type="asset")
    b1 = api.post("/api/v1/accounting/bank-accounts/", {"name": "CBE main", "account": a1.id, "is_default": True}, format="json")
    assert b1.status_code == 201, b1.data
    b2 = api.post("/api/v1/accounting/bank-accounts/", {"name": "Awash", "account": a2.id}, format="json").data
    assert BankAccount.objects.filter(organization=org, is_default=True).count() == 1
    g = Guest.objects.create(organization=org, full_name="Banker")
    r = _res(api, hotel, g).data

    def pay(**hdr):
        assert api.post(f"/api/v1/hotel/reservations/{r['id']}/payment/", {"amount": "100", "method": "bank_transfer", "date": str(T)}, format="json", **hdr).status_code == 200
        return FolioPayment.objects.filter(reservation_id=r["id"]).order_by("-id").first().journal.lines.filter(debit__gt=0).first().account

    assert pay() == a1                                                                        # nothing chosen: the default account
    assert pay(HTTP_X_BANK_ACCOUNT=str(b2["id"])) == a2                                       # chosen: that account
    assert api.post(f"/api/v1/hotel/reservations/{r['id']}/payment/", {"amount": "5", "method": "bank_transfer", "date": str(T)}, format="json",
                    HTTP_X_BANK_ACCOUNT="999999").status_code == 400                          # unknown account is refused
    # the header leaves nothing behind for the next request
    assert pay() == a1


def test_bank_account_setup_is_read_by_front_desk_but_written_by_finance(org, hotel):
    acct = Account.objects.create(organization=org, code="9130", name="Bank X", type="asset")
    desk = client_for(make_user(org, Role.RECEPTIONIST, "desk_x"))
    assert desk.get("/api/v1/accounting/bank-accounts/").status_code == 200
    assert desk.post("/api/v1/accounting/bank-accounts/", {"name": "Mine", "account": acct.id}, format="json").status_code == 403


# ------------------------------------------------------------------ HR units
def _rows(r):
    return r.data["results"] if isinstance(r.data, dict) and "results" in r.data else r.data


def _emp(api, **kw):
    body = {"full_name": "Worker", "hire_date": "2025-01-01", "basic_salary": "8000"} | kw
    r = api.post("/api/v1/hr/employees/", body, format="json")
    assert r.status_code == 201, r.data
    return r.data


def test_each_hr_unit_has_its_own_payroll(org, api):
    hot = api.post("/api/v1/hr/units/", {"name": "Hotel", "code": "hot"}, format="json").data
    mall = api.post("/api/v1/hr/units/", {"name": "Mall A", "code": "MA"}, format="json").data
    _emp(api, full_name="H1", unit=hot["id"])
    _emp(api, full_name="H2", unit=hot["id"])
    _emp(api, full_name="M1", unit=mall["id"])
    assert len(_rows(api.get(f"/api/v1/hr/employees/?unit={hot['id']}"))) == 2
    p = api.post("/api/v1/hr/payroll/", {"year": 2026, "month": 3}, format="json")
    assert p.status_code == 400                                                                # units exist: say which one
    h = api.post("/api/v1/hr/payroll/", {"year": 2026, "month": 3, "unit": hot["id"]}, format="json")
    assert h.status_code == 201, h.data
    assert h.data["employees"] == 2 and h.data["unit_name"] == "Hotel" and h.data["number"].endswith("-HOT")
    m = api.post("/api/v1/hr/payroll/", {"year": 2026, "month": 3, "unit": mall["id"]}, format="json")
    assert m.status_code == 201 and m.data["employees"] == 1                                   # same month, another unit: allowed
    assert api.post("/api/v1/hr/payroll/", {"year": 2026, "month": 3, "unit": mall["id"]}, format="json").status_code == 400   # twice for one unit: not


def test_hr_staff_assigned_to_a_unit_see_only_that_unit(org, api):
    hot = api.post("/api/v1/hr/units/", {"name": "Hotel", "code": "HOT"}, format="json").data
    mall = api.post("/api/v1/hr/units/", {"name": "Mall A", "code": "MA"}, format="json").data
    _emp(api, full_name="H1", unit=hot["id"])
    _emp(api, full_name="M1", unit=mall["id"])
    hr_user = make_user(org, Role.HR_MANAGER, "hr_hotel")
    assert api.patch(f"/api/v1/hr/units/{hot['id']}/", {"staff": [hr_user.id]}, format="json").status_code == 200
    mine = client_for(hr_user)
    names = [e["full_name"] for e in _rows(mine.get("/api/v1/hr/employees/"))]
    assert names == ["H1"]
    assert mine.post("/api/v1/hr/employees/", {"full_name": "X", "hire_date": "2025-01-01", "basic_salary": "1", "unit": mall["id"]}, format="json").status_code == 400
    assert mine.post("/api/v1/hr/payroll/", {"year": 2026, "month": 4, "unit": mall["id"]}, format="json").status_code == 400
    assert mine.patch(f"/api/v1/hr/units/{mall['id']}/", {"staff": [hr_user.id]}, format="json").status_code == 400      # only the administrator assigns managers
    from apps.hr.models import Employee
    assert hr.unit_scope(hr_user, Employee.objects.all()).count() == 1


def test_a_unit_with_people_cannot_be_deleted(org, api):
    u = api.post("/api/v1/hr/units/", {"name": "Hotel", "code": "HOT"}, format="json").data
    _emp(api, unit=u["id"])
    assert api.delete(f"/api/v1/hr/units/{u['id']}/").status_code == 400
