from datetime import date
from decimal import Decimal

import pytest

from apps.accounting import services as acc
from apps.core.exceptions import DomainError
from apps.hotel import services as hs
from apps.hotel.models import FolioCharge, Guest, HousekeepingTask, Reservation, Room

D = Decimal
d = lambda day: date(2026, 3, day)


def guest(org, name="Guest One"):
    return Guest.objects.create(organization=org, full_name=name)


def book(org, h, ci, co, room=None, **kw):
    return hs.create_reservation(hotel=h.hotel, guest=guest(org), room_type=h.rt, check_in=d(ci), check_out=d(co), room=room, **kw)


def tb(org, code, side):
    row = next((r for r in acc.trial_balance(org)["rows"] if r["code"] == code), None)
    return row[side] if row else D("0")


def test_room_cannot_be_double_booked(org, hotel):
    book(org, hotel, 10, 12, room=hotel.r1)
    with pytest.raises(DomainError, match="already booked"):
        book(org, hotel, 11, 13, room=hotel.r1)
    book(org, hotel, 12, 14, room=hotel.r1)  # check-out day is free for the next guest


def test_cannot_overbook_room_type(org, hotel):
    book(org, hotel, 10, 12)
    book(org, hotel, 10, 12)
    with pytest.raises(DomainError, match="No Standard rooms"):
        book(org, hotel, 11, 13)
    book(org, hotel, 12, 14)  # different dates are fine


def test_cancelled_booking_releases_inventory(org, hotel):
    a = book(org, hotel, 10, 12); book(org, hotel, 10, 12)
    hs.cancel_reservation(a)
    book(org, hotel, 10, 12)


def test_occupancy_limit_and_dates_validated(org, hotel):
    with pytest.raises(DomainError):
        book(org, hotel, 10, 12, adults=3)
    with pytest.raises(DomainError):
        book(org, hotel, 12, 10)


def test_check_in_requires_ready_room(org, hotel):
    r = book(org, hotel, 10, 12, room=hotel.r1)
    Room.objects.filter(pk=hotel.r1.pk).update(status="dirty")
    with pytest.raises(DomainError, match="not ready"):
        hs.check_in(r, on=d(10))
    Room.objects.filter(pk=hotel.r1.pk).update(status="available")
    r = hs.check_in(r, on=d(10))
    hotel.r1.refresh_from_db()
    assert r.status == "checked_in" and hotel.r1.occupied


def test_check_in_auto_assigns_a_clean_room(org, hotel):
    r = hs.check_in(book(org, hotel, 10, 12), on=d(10))
    assert r.room_id in (hotel.r1.id, hotel.r2.id)


def test_night_audit_charges_each_night_once_with_tax(org, hotel):
    r = hs.check_in(book(org, hotel, 10, 12, room=hotel.r1), on=d(10))
    a = hs.night_audit(hotel.hotel, d(10))
    assert a["rooms_charged"] == 1 and a["room_revenue"] == D("2000.00")
    again = hs.night_audit(hotel.hotel, d(10))
    assert again["rooms_charged"] == 0 and again["already_charged"] == 1  # idempotent
    hs.night_audit(hotel.hotel, d(11))
    assert hs.night_audit(hotel.hotel, d(12))["rooms_charged"] == 0  # check-out day is not a night
    assert FolioCharge.objects.filter(reservation=r).count() == 2
    ch = FolioCharge.objects.filter(reservation=r).first()
    assert ch.tax_amount == D("300.00")  # from the configured VAT rate
    assert tb(org, "4100", "credit") == D("4000.00") and tb(org, "1120", "debit") == D("4600.00")
    assert acc.trial_balance(org)["balanced"]


def test_checkout_blocked_until_balance_settled(org, hotel):
    r = hs.check_in(book(org, hotel, 10, 12, room=hotel.r1), on=d(10))
    hs.night_audit(hotel.hotel, d(10)); hs.night_audit(hotel.hotel, d(11))
    with pytest.raises(DomainError, match="Outstanding"):
        hs.check_out(r, on=d(12))
    hs.take_payment(r, 4600, "cash", d(12))
    r = hs.check_out(r, on=d(12))
    hotel.r1.refresh_from_db()
    assert r.status == "checked_out" and hotel.r1.status == "dirty" and not hotel.r1.occupied
    assert HousekeepingTask.objects.filter(room=hotel.r1, status="pending").count() == 1
    assert tb(org, "1120", "debit") == tb(org, "1120", "credit")  # guest receivable fully cleared


def test_deposit_is_a_liability_then_applied_at_checkout(org, hotel):
    r = book(org, hotel, 10, 12, room=hotel.r1)
    hs.take_payment(r, 1000, "bank_transfer", d(8), kind="deposit")
    assert tb(org, "2110", "credit") == D("1000.00")
    assert acc.income_statement(org, date(2026, 1, 1), date(2026, 12, 31))["total_revenue"] == 0
    hs.check_in(r, on=d(10)); hs.night_audit(hotel.hotel, d(10)); hs.night_audit(hotel.hotel, d(11))
    hs.take_payment(r, 3600, "cash", d(12))
    hs.check_out(r, on=d(12))
    assert tb(org, "2110", "credit") == tb(org, "2110", "debit")  # deposit liability cleared
    assert acc.trial_balance(org)["balanced"]


def test_unused_deposit_is_refunded_at_checkout(org, hotel):
    r = book(org, hotel, 10, 12, room=hotel.r1)
    hs.take_payment(r, 5000, "cash", d(9), kind="deposit")
    hs.check_in(r, on=d(10)); hs.night_audit(hotel.hotel, d(10)); hs.night_audit(hotel.hotel, d(11))
    hs.check_out(r, on=d(12))
    assert r.payments.filter(kind="refund").get().amount == D("400.00")  # 5000 - 4600


def test_duplicate_guest_payment_reference_rejected(org, hotel):
    r = book(org, hotel, 10, 12)
    hs.take_payment(r, 100, "telebirr", d(9), reference="T-1")
    with pytest.raises(DomainError):
        hs.take_payment(r, 100, "telebirr", d(9), reference="T-1")


def test_stats_adr_revpar_occupancy(org, hotel):
    r = hs.check_in(book(org, hotel, 10, 12, room=hotel.r1), on=d(10))
    hs.night_audit(hotel.hotel, d(10)); hs.night_audit(hotel.hotel, d(11))
    s = hs.stats(hotel.hotel, d(10), d(12))
    assert s["room_nights_available"] == 6 and s["room_nights_sold"] == 2
    assert s["occupancy_percent"] == 33.3 and s["adr"] == D("2000.00") and s["revpar"] == D("666.67")


def test_housekeeping_returns_room_to_service(org, hotel):
    r = hs.check_in(book(org, hotel, 10, 11, room=hotel.r1), on=d(10))
    hs.night_audit(hotel.hotel, d(10)); hs.take_payment(r, 2300, "cash", d(11)); hs.check_out(r, on=d(11))
    t = HousekeepingTask.objects.get(room=hotel.r1)
    hs.start_cleaning(t)
    hotel.r1.refresh_from_db(); assert hotel.r1.status == "cleaning"
    hs.complete_cleaning(t)
    hotel.r1.refresh_from_db(); assert hotel.r1.status == "available"


def test_room_transfer(org, hotel):
    r = hs.check_in(book(org, hotel, 10, 12, room=hotel.r1), on=d(10))
    hs.transfer_room(r, hotel.r2)
    hotel.r1.refresh_from_db(); hotel.r2.refresh_from_db()
    assert hotel.r1.status == "dirty" and not hotel.r1.occupied and hotel.r2.occupied


def test_no_show_marked_by_night_audit(org, hotel):
    r = book(org, hotel, 10, 12)
    assert hs.night_audit(hotel.hotel, d(11))["no_shows"] == 1
    r.refresh_from_db(); assert r.status == "no_show"


def test_room_history_shows_stays_folio_and_daily_status(org, hotel, api):
    r = hs.check_in(book(org, hotel, 10, 12, room=hotel.r1), on=d(10))
    hs.night_audit(hotel.hotel, d(10))
    book(org, hotel, 20, 22, room=hotel.r1)
    out = api.get(f"/api/v1/hotel/rooms/{hotel.r1.id}/history/", {"start": "2026-03-08", "end": "2026-03-25"})
    assert out.status_code == 200, out.data
    assert out.data["summary"]["stays"] == 2 and out.data["summary"]["nights_occupied"] == 2 and out.data["summary"]["nights_reserved"] == 2
    stay = next(s for s in out.data["stays"] if s["id"] == r.id)
    assert stay["guest"]["name"] == "Guest One" and len(stay["charges"]) == 1 and D(str(stay["folio"]["charges_total"])) == D("2300.00")
    states = {str(x["date"]): x["state"] for x in out.data["days"]}
    assert states["2026-03-10"] == "occupied" and states["2026-03-20"] == "reserved" and states["2026-03-15"] == "vacant"
    assert api.get(f"/api/v1/hotel/rooms/{hotel.r1.id}/history/", {"start": "2026-03-25", "end": "2026-03-01"}).status_code == 400
