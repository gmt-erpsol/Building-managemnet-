from collections import defaultdict
from datetime import date as Date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone

from apps.accounting import rules
from apps.accounting import services as acc
from apps.accounting.services import D, ZERO
from apps.accounting.tax import calc_tax, price_split, tax_account
from apps.core.exceptions import DomainError
from apps.core.models import record_audit
from apps.core.numbering import next_number

from .models import (ACTIVE_RES, FolioCharge, FolioPayment, HousekeepingTask, Outlet, OutletSale, Reservation, Room, RoomType)

REVENUE_KEY = {"room": "hotel_room_revenue", "food_beverage": "fnb_revenue"}


def _today():
    return timezone.localdate()


# ---------- availability & reservations ----------
def rooms_free(hotel, check_in, check_out, room_type=None):
    """Sellable rooms with no active reservation overlapping [check_in, check_out)."""
    busy = Reservation.objects.filter(hotel=hotel, status__in=ACTIVE_RES, room__isnull=False,
                                      check_in__lt=check_out, check_out__gt=check_in).values_list("room_id", flat=True)
    qs = Room.objects.filter(hotel=hotel).exclude(status__in=Room.NOT_SELLABLE).exclude(id__in=list(busy))
    return qs.filter(room_type=room_type) if room_type else qs


def type_availability(hotel, room_type, check_in, check_out, exclude_pk=None) -> int:
    """Rooms of a type still sellable, counting unassigned reservations as consuming inventory."""
    total = Room.objects.filter(hotel=hotel, room_type=room_type).exclude(status__in=Room.NOT_SELLABLE).count()
    booked = (Reservation.objects.filter(hotel=hotel, room_type=room_type, status__in=ACTIVE_RES,
                                         check_in__lt=check_out, check_out__gt=check_in)
              .exclude(pk=exclude_pk).count())
    return total - booked


@transaction.atomic
def create_reservation(*, hotel, guest, room_type, check_in, check_out, rate=None, room=None, adults=1, children=0,
                       source="direct", company="", notes="", user=None) -> Reservation:
    if check_out <= check_in:
        raise DomainError("Check-out must be after check-in.")
    if room_type.hotel_id != hotel.id or guest.organization_id != hotel.organization_id:
        raise DomainError("Invalid reference.")
    if adults + children > room_type.max_occupancy:
        raise DomainError(f"{room_type.name} sleeps at most {room_type.max_occupancy}.")
    from apps.core.models import Organization
    Organization.objects.select_for_update().get(pk=hotel.organization_id)
    if type_availability(hotel, room_type, check_in, check_out) < 1:
        raise DomainError(f"No {room_type.name} rooms available for these dates.")
    if room is not None and room.room_type_id != room_type.id:
        raise DomainError("Room does not match the room type.")
    if room is not None and room.status in Room.NOT_SELLABLE:
        raise DomainError(f"Room {room.number} cannot be sold now ({room.status.replace('_', ' ')}). Choose another room or leave the room open.")
    number = next_number(hotel.organization, Reservation, "number", "RSV", check_in.year)
    r = Reservation(organization=hotel.organization, number=number, hotel=hotel, guest=guest, room_type=room_type,
                    room=room, check_in=check_in, check_out=check_out, adults=adults, children=children,
                    rate=D(rate if rate is not None else room_type.base_rate), source=source, company=company,
                    notes=notes, created_by=user)
    r.save()  # model enforces room double-booking
    record_audit(user, "reservation.create", r, number=number)
    return r


@transaction.atomic
def extend_stay(res: Reservation, new_check_out, user=None) -> Reservation:
    """Move the check-out date later (a guest who wants to stay longer, including one whose end day has been reached). The same room
    is kept when nobody else has it; otherwise the message says who, so the desk can move the guest to another room instead."""
    from apps.core.models import Organization
    Organization.objects.select_for_update().get(pk=res.organization_id)
    res = Reservation.objects.select_related("room", "room_type").get(pk=res.pk)
    if res.status not in (Reservation.Status.RESERVED, Reservation.Status.CHECKED_IN):
        raise DomainError("Only a reservation that has not checked out, or a guest in the house, can be extended.")
    if new_check_out <= res.check_out:
        raise DomainError("The new check-out date must be later than the current one.")
    if res.room_id:
        clash = (Reservation.objects.filter(room_id=res.room_id, status__in=ACTIVE_RES, check_in__lt=new_check_out, check_out__gt=res.check_out)
                 .exclude(pk=res.pk).order_by("check_in").first())
        if clash:
            raise DomainError(f"Room {res.room.number} is booked from {clash.check_in} ({clash.number}). Extend up to {clash.check_in}, or move the guest to another room first.")
        if res.room.status in Room.NOT_SELLABLE:
            raise DomainError(f"Room {res.room.number} is {res.room.status.replace('_', ' ')}.")
    elif type_availability(res.hotel, res.room_type, res.check_out, new_check_out, exclude_pk=res.pk) < 1:
        raise DomainError(f"No {res.room_type.name} rooms available for the extra nights.")
    old = res.check_out
    res.check_out = new_check_out
    res.save()
    record_audit(user, "reservation.extend", res, frm=str(old), to=str(new_check_out))
    return res


@transaction.atomic
def cancel_reservation(res: Reservation, user=None, no_show=False, deposit=None, method="cash", on=None) -> Reservation:
    """Cancel a reservation that has not checked in. A deposit held must be dealt with: `deposit="refund"` gives it back (by `method`),
    `deposit="forfeit"` keeps it as income according to the hotel's cancellation policy."""
    res = Reservation.objects.get(pk=res.pk)
    if res.status != Reservation.Status.RESERVED:
        raise DomainError("Only reservations that have not checked in can be cancelled.")
    held = folio(res)["deposit_balance"]
    if held > 0:
        if deposit not in ("refund", "forfeit"):
            raise DomainError(f"A deposit of {held} is held for this reservation. Choose what happens to it: refund it to the guest or forfeit it (cancellation policy).")
        take_payment(res, held, method, on or Date.today(), kind=deposit, user=user)
    res.status = Reservation.Status.NO_SHOW if no_show else Reservation.Status.CANCELLED
    res.save(update_fields=["status"])
    record_audit(user, "reservation.no_show" if no_show else "reservation.cancel", res)
    return res


# ---------- folio / accounting ----------
def _method_account(org, method):
    return rules.method_account(org, method)


def _hotel_ctx(hotel):
    ctx, dims = rules.place_context(hotel.building, hotel.floor, hotel.property)
    return ctx, dims


@transaction.atomic
def add_charge(res: Reservation, kind, description, amount, date, user=None) -> FolioCharge:
    """Post a guest charge: Dr guest receivable / Cr revenue / Cr tax payable (tax from configurable rates)."""
    org = res.organization
    if res.status not in (Reservation.Status.CHECKED_IN, Reservation.Status.RESERVED):
        raise DomainError("Charges can only be posted to open reservations.")
    if D(amount) <= 0:
        raise DomainError("Charge amount must be greater than zero.")
    net, tax, rate = price_split(org, amount, date)       # the same tax rules as rent invoices: honours "prices include tax"
    ch = FolioCharge.objects.create(organization=org, reservation=res, date=date, kind=kind, description=description,
                                    amount=net, tax_amount=tax)
    comps = [{"role": "receivable", "amount": net + tax, "description": res.number},
             {"role": "revenue", "amount": net, "account": REVENUE_KEY.get(kind, "other_revenue"), "description": description}]
    if tax:
        comps.append({"role": "tax", "amount": tax, "account": tax_account(org, rate), "description": f"Tax {res.number}"})
    ctx, dims = _hotel_ctx(res.hotel)
    ctx["purpose"] = kind
    je = rules.post_event(org, "hotel.charge", date, comps, ctx=ctx, dims=dims, memo=f"{res.number} {description}", user=user,
                          source_type="folio_charge", source_id=ch.pk, idempotency_key=f"folio-charge-{ch.pk}")
    ch.journal = je
    ch.save(update_fields=["journal"])
    return ch


@transaction.atomic
def give_discount(res: Reservation, amount, reason, date, user=None):
    """Reduce a guest's bill. `amount` is net of tax; the tax on it is reversed too. Cannot exceed what is still owed."""
    from .models import FolioDiscount
    org = res.organization
    if D(amount) <= 0:
        raise DomainError("Discount must be greater than zero.")
    if not (reason or "").strip():
        raise DomainError("A reason is required for a discount.")
    net, tax, rate = price_split(org, amount, date)
    if net + tax > folio(res)["balance_due"]:
        raise DomainError("The discount is more than the balance still due on this folio.")
    d = FolioDiscount.objects.create(organization=org, reservation=res, date=date, reason=reason.strip(), amount=net, tax_amount=tax)
    comps = [{"role": "discount", "amount": net, "description": reason}, {"role": "receivable", "amount": net + tax, "description": res.number}]
    if tax:
        comps.append({"role": "tax", "amount": tax, "account": tax_account(org, rate), "description": f"Tax reversed {res.number}"})
    ctx, dims = _hotel_ctx(res.hotel)
    d.journal = rules.post_event(org, "hotel.discount", date, comps, ctx=ctx, dims=dims, memo=f"{res.number} discount: {reason}", user=user,
                                 source_type="folio_discount", source_id=d.pk, idempotency_key=f"folio-discount-{d.pk}")
    d.save(update_fields=["journal"])
    record_audit(user, "folio.discount", res, amount=str(net), reason=reason)
    return d


@transaction.atomic
def take_payment(res: Reservation, amount, method, date, kind="payment", reference="", user=None) -> FolioPayment:
    org = res.organization
    amount = D(amount)
    if amount <= 0:
        raise DomainError("Amount must be greater than zero.")
    if reference and FolioPayment.objects.filter(organization=org, method=method, reference=reference).exists():
        raise DomainError("A payment with this method and reference already exists (duplicate).")
    pay_acct = _method_account(org, method)
    if kind == "refund":
        if amount > folio(res)["deposit_balance"]:
            raise DomainError("Refund exceeds the deposit held.")
        event, comps = "hotel.refund", [{"role": "deposit", "amount": amount}, {"role": "settlement", "amount": amount, "account": pay_acct}]
    elif kind == "forfeit":
        if amount > folio(res)["deposit_balance"]:
            raise DomainError("Forfeit exceeds the deposit held.")
        event, comps = "hotel.deposit.forfeit", [{"role": "deposit", "amount": amount}, {"role": "income", "amount": amount}]
    elif kind == "deposit":
        event, comps = "hotel.deposit", [{"role": "settlement", "amount": amount, "account": pay_acct}, {"role": "deposit", "amount": amount}]
    else:
        event, comps = "hotel.payment", [{"role": "settlement", "amount": amount, "account": pay_acct}, {"role": "receivable", "amount": amount}]
    number = next_number(org, FolioPayment, "receipt_no", "HRC", date.year)
    p = FolioPayment.objects.create(organization=org, reservation=res, date=date, kind=kind, method=method,
                                    amount=amount, reference=reference, receipt_no=number)
    ctx, dims = _hotel_ctx(res.hotel)
    p.journal = rules.post_event(org, event, date, comps, ctx=ctx, dims=dims, memo=f"{number} {res.number}", user=user,
                                 source_type="folio_payment", source_id=p.pk, idempotency_key=f"folio-payment-{p.pk}")
    p.save(update_fields=["journal"])
    return p


def folio(res: Reservation):
    ch = list(res.charges.all())
    pays = list(res.payments.all())
    charges = sum((c.amount + c.tax_amount for c in ch), ZERO) - sum((d.amount + d.tax_amount for d in res.discounts.all()), ZERO)
    paid = sum((p.amount for p in pays if p.kind == "payment"), ZERO)
    dep = sum((p.amount for p in pays if p.kind == "deposit"), ZERO)
    refunds = sum((p.amount for p in pays if p.kind in ("refund", "forfeit")), ZERO)
    deposit_balance = dep - refunds - res.deposit_applied
    return {"charges_total": charges, "paid": paid, "deposits": dep, "refunds": refunds,
            "deposit_applied": res.deposit_applied, "deposit_balance": deposit_balance,
            "balance_due": charges - paid - res.deposit_applied}


# ---------- front desk ----------
@transaction.atomic
def check_in(res: Reservation, room=None, user=None, on=None) -> Reservation:
    res = Reservation.objects.select_related("room", "hotel").get(pk=res.pk)
    on = on or _today()
    if res.status != Reservation.Status.RESERVED:
        raise DomainError("Only reserved bookings can be checked in.")
    if on >= res.check_out:
        raise DomainError("This reservation's stay has already ended.")
    room = room or res.room
    if room is None:
        free = [r for r in rooms_free(res.hotel, res.check_in, res.check_out, res.room_type) if r.status in Room.READY and not r.occupied]
        if not free:
            raise DomainError("No clean room of this type is ready. Assign a room or wait for housekeeping.")
        room = free[0]
    if room.hotel_id != res.hotel_id:
        raise DomainError("Invalid room for this reservation.")
    if room.occupied or room.status not in Room.READY:
        raise DomainError(f"Room {room.number} is not ready (status: {room.status}{', occupied' if room.occupied else ''}).")
    res.room = room
    res.status = Reservation.Status.CHECKED_IN
    res.actual_check_in = timezone.now()
    res.save()  # re-validates double booking
    Room.objects.filter(pk=room.pk).update(occupied=True)
    record_audit(user, "reservation.check_in", res, room=room.number)
    return res


@transaction.atomic
def check_out(res: Reservation, user=None, on=None) -> Reservation:
    res = Reservation.objects.select_related("room", "organization").get(pk=res.pk)
    on = on or _today()
    org = res.organization
    if res.status != Reservation.Status.CHECKED_IN:
        raise DomainError("Only checked-in guests can be checked out.")
    f = folio(res)
    due_before_deposit = f["charges_total"] - f["paid"]
    apply = min(f["deposit_balance"], max(due_before_deposit, ZERO))
    if apply > 0:  # deposit liability becomes settlement of the guest receivable
        ctx, dims = _hotel_ctx(res.hotel)
        rules.post_event(org, "hotel.deposit.apply", on, [{"role": "deposit", "amount": apply}, {"role": "receivable", "amount": apply}], ctx=ctx, dims=dims,
                         memo=f"Apply deposit {res.number}", user=user, source_type="deposit_apply", source_id=res.pk, idempotency_key=f"deposit-apply-{res.pk}")
        res.deposit_applied += apply
        res.save(update_fields=["deposit_applied"])
    f = folio(res)
    if f["balance_due"] > 0:
        raise DomainError(f"Outstanding balance {f['balance_due']}. Collect payment before check-out.")
    if f["deposit_balance"] > 0:
        take_payment(res, f["deposit_balance"], "cash", on, kind="refund", user=user)  # return unused deposit
    res.status = Reservation.Status.CHECKED_OUT
    res.actual_check_out = timezone.now()
    res.save(update_fields=["status", "actual_check_out"])
    from apps.portals import services as portal_services
    portal_services.end_stay_logins(res, user)             # the guest's portal login for this stay stops working
    Room.objects.filter(pk=res.room_id).update(occupied=False, status=Room.Status.DIRTY)
    HousekeepingTask.objects.create(organization=org, room=res.room, date=on, notes=f"Check-out {res.number}")
    record_audit(user, "reservation.check_out", res)
    return res


@transaction.atomic
def transfer_room(res: Reservation, new_room: Room, user=None) -> Reservation:
    res = Reservation.objects.select_related("room").get(pk=res.pk)
    if res.status != Reservation.Status.CHECKED_IN:
        raise DomainError("Only in-house guests can be moved.")
    if new_room.hotel_id != res.hotel_id or new_room.occupied or new_room.status not in Room.READY:
        raise DomainError("The new room is not ready.")
    old = res.room
    res.room = new_room
    res.save()
    Room.objects.filter(pk=old.pk).update(occupied=False, status=Room.Status.DIRTY)
    Room.objects.filter(pk=new_room.pk).update(occupied=True)
    HousekeepingTask.objects.create(organization=res.organization, room=old, date=_today(), notes="Room transfer")
    record_audit(user, "reservation.transfer", res, frm=old.number, to=new_room.number)
    return res


# ---------- night audit ----------
@transaction.atomic
def night_audit(hotel, date: Date, user=None, mark_no_shows=True):
    """Idempotent: charges one room-night per in-house reservation (DB constraint prevents doubles)."""
    charged, revenue, skipped = 0, ZERO, 0
    for res in Reservation.objects.filter(hotel=hotel, status=Reservation.Status.CHECKED_IN, check_in__lte=date, check_out__gt=date):
        if FolioCharge.objects.filter(reservation=res, kind="room", date=date).exists():
            skipped += 1
            continue
        ch = add_charge(res, "room", f"Room {res.room.number} · night of {date:%d %b %Y}", res.rate, date, user)
        charged += 1
        revenue += ch.amount
    no_shows = 0
    if mark_no_shows:
        for res in Reservation.objects.filter(hotel=hotel, status=Reservation.Status.RESERVED, check_in__lt=date):
            cancel_reservation(res, user, no_show=True)
            no_shows += 1
    record_audit(user, "hotel.night_audit", None, organization=hotel.organization, date=str(date), charged=charged)
    return {"date": date, "rooms_charged": charged, "already_charged": skipped, "room_revenue": revenue, "no_shows": no_shows}


# ---------- housekeeping ----------
@transaction.atomic
def start_cleaning(task: HousekeepingTask, user=None):
    if task.status != "pending":
        raise DomainError("Task already started.")
    task.status, task.assigned_to = "in_progress", user
    task.save(update_fields=["status", "assigned_to"])
    Room.objects.filter(pk=task.room_id).update(status=Room.Status.CLEANING)
    return task


@transaction.atomic
def complete_cleaning(task: HousekeepingTask, user=None):
    if task.status == "done":
        raise DomainError("Task already completed.")
    task.status, task.completed_at = "done", timezone.now()
    task.save(update_fields=["status", "completed_at"])
    Room.objects.filter(pk=task.room_id, occupied=False).update(status=Room.Status.AVAILABLE)
    return task


def sync_housekeeping(org, user=None):
    """Keep the housekeeping list and the room status telling the same story. A room can become dirty or 'cleaning' without a task (moved on the
    room board, edited, or set by hand), and a task can stay open after its room was cleaned another way. Missing tasks are created, open tasks
    of rooms that are clean again are closed."""
    today = _today()
    open_ = {t.room_id: t for t in HousekeepingTask.objects.filter(organization=org, status__in=["pending", "in_progress"])}
    made = closed = 0
    for r in Room.objects.filter(organization=org, status__in=[Room.Status.DIRTY, Room.Status.CLEANING]):
        t = open_.get(r.pk)
        if t is None:
            HousekeepingTask.objects.create(organization=org, room=r, date=today, notes="Found dirty",
                                            status="in_progress" if r.status == Room.Status.CLEANING else "pending",
                                            assigned_to=user if r.status == Room.Status.CLEANING and getattr(user, "pk", None) else None)
            made += 1
        elif r.status == Room.Status.CLEANING and t.status == "pending":
            HousekeepingTask.objects.filter(pk=t.pk).update(status="in_progress")
    clean = Room.objects.filter(organization=org, status__in=[Room.Status.AVAILABLE, Room.Status.INSPECTED]).values_list("pk", flat=True)
    for rid in clean:
        t = open_.get(rid)
        if t is not None:
            HousekeepingTask.objects.filter(pk=t.pk).update(status="done", completed_at=timezone.now())
            closed += 1
    return {"created": made, "closed": closed}


# ---------- reports ----------
def stats(hotel, start: Date, end: Date):
    """Occupancy, ADR and RevPAR over [start, end] inclusive, from posted room charges."""
    days = (end - start).days + 1
    rooms = Room.objects.filter(hotel=hotel).exclude(status="out_of_order").count()
    avail = rooms * days
    rc = FolioCharge.objects.filter(reservation__hotel=hotel, kind="room", date__range=(start, end))
    sold = rc.count()
    rev = D(rc.aggregate(s=Sum("amount"))["s"])
    by_type = defaultdict(lambda: {"nights": 0, "revenue": ZERO})
    for c in rc.select_related("reservation__room_type"):
        d = by_type[c.reservation.room_type.name]
        d["nights"] += 1
        d["revenue"] += c.amount
    by_source = defaultdict(lambda: ZERO)
    for c in rc.select_related("reservation"):
        by_source[c.reservation.source] += c.amount
    res = Reservation.objects.filter(hotel=hotel, check_in__range=(start, end))
    n, canc, ns = res.count(), res.filter(status="cancelled").count(), res.filter(status="no_show").count()
    return {"start": start, "end": end, "rooms": rooms, "room_nights_available": avail, "room_nights_sold": sold,
            "occupancy_percent": round(sold * 100 / avail, 1) if avail else 0,
            "adr": D(rev / sold) if sold else ZERO, "revpar": D(rev / avail) if avail else ZERO, "room_revenue": rev,
            "by_room_type": [{"name": k, **v} for k, v in by_type.items()],
            "by_source": [{"source": k, "revenue": v} for k, v in by_source.items()],
            "reservations": n, "cancellation_rate": round(canc * 100 / n, 1) if n else 0,
            "no_show_rate": round(ns * 100 / n, 1) if n else 0}


def frontdesk(hotel, on: Date):
    base = Reservation.objects.filter(hotel=hotel).select_related("guest", "room", "room_type")
    return {"date": on,
            "arrivals": base.filter(status="reserved", check_in=on),
            "departures": base.filter(status="checked_in", check_out=on),
            "in_house": base.filter(status="checked_in")}


@transaction.atomic
def record_outlet_sale(outlet: Outlet, amount, method, date, description="", user=None, vat=True) -> OutletSale:
    """Cash / bank sale at a cafe, restaurant or service outlet. Posted through the 'outlet.sale' rule (default: Dr cash or bank / Cr the
    outlet's revenue account / Cr tax payable). The outlet's building, floor and cost centre become ledger dimensions."""
    org = outlet.organization
    if D(amount) <= 0:
        raise DomainError("Sale amount must be greater than zero.")
    if method not in ("cash", "bank_transfer", "cheque", "card"):
        raise DomainError("Payment method must be cash, bank_transfer, cheque or card.")
    if not outlet.is_active:
        raise DomainError("This outlet is not active.")
    net, tax, rate = price_split(org, amount, date, applicable=vat)
    number = next_number(org, OutletSale, "number", "OSL", date.year)
    sale = OutletSale.objects.create(organization=org, number=number, outlet=outlet, date=date, description=description, amount=net, tax_amount=tax, method=method,
                                     created_by=user if getattr(user, "pk", None) else None)
    comps = [{"role": "settlement", "amount": net + tax, "account": rules.method_account(org, method), "description": number},
             {"role": "revenue", "amount": net, "account": outlet.revenue_key, "description": description or outlet.name}]
    if tax:
        comps.append({"role": "tax", "amount": tax, "account": tax_account(org, rate), "description": f"Tax {number}"})
    ctx, dims = rules.place_context(outlet.building, outlet.floor, outlet.building.property, outlet.cost_center)
    ctx["purpose"] = outlet.kind
    je = rules.post_event(org, "outlet.sale", date, comps, ctx=ctx, dims=dims, memo=f"{number} {outlet.name}", user=user, source_type="outlet_sale",
                          source_id=sale.pk, idempotency_key=f"outlet-sale-{sale.pk}")
    sale.journal = je
    sale.save(update_fields=["journal"])
    record_audit(user, "outlet.sale", sale, number=number, amount=str(net))
    return sale
