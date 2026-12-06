from datetime import date as _date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone

from apps.core.exceptions import DomainError
from apps.core.models import record_audit
from apps.core.numbering import next_number

from .models import (DiningTable, FnbOrder, FnbOrderLine, FnbPayment, LeaseFnbTerms, MenuItem, OutletShift, Recipe, SalesDeclaration)

D = lambda v: Decimal(str(v or 0))
Q2 = Decimal("0.01")
MAP_METHOD = {"cash": "cash", "card": "card", "mobile": "bank_transfer"}


def _open_check(order):
    if order.status != FnbOrder.Status.OPEN:
        raise DomainError("This order is already closed.")


def recalc(order):
    lines = [l for l in order.lines.all() if l.status != "void"]
    sub = sum((l.price * l.qty for l in lines), Decimal("0"))
    sc = (sub * order.outlet.service_charge_pct / 100).quantize(Q2)
    order.subtotal, order.service_charge = sub.quantize(Q2), sc
    order.total = max(Decimal("0"), order.subtotal + sc - order.discount).quantize(Q2)
    order.save(update_fields=["subtotal", "service_charge", "total"])
    return order


def current_shift(outlet):
    return OutletShift.objects.filter(outlet=outlet, closed_at__isnull=True).first()


@transaction.atomic
def open_order(outlet, user, kind="dine_in", table=None, reservation=None, guests=1, note="", source="staff"):
    if not outlet.is_active or not outlet.fnb_enabled:
        raise DomainError("This outlet is not set up for ordering. Switch on the food & beverage system for it first.")
    if kind not in ("dine_in", "takeaway", "room"):
        raise DomainError("Order type must be dine in, takeaway or room.")
    if table is not None:
        if table.outlet_id != outlet.pk:
            raise DomainError("That table belongs to another outlet.")
        if FnbOrder.objects.filter(outlet=outlet, table=table, status="open").exists():
            raise DomainError("That table already has an open order.")
    if kind == "room":
        if reservation is None or reservation.status != "checked_in":
            raise DomainError("A room order needs a guest who is checked in.")
        if outlet.operator_type != "owner":
            raise DomainError("Room orders are only for outlets run by the company.")
    org = outlet.organization
    o = FnbOrder.objects.create(organization=org, outlet=outlet, number=next_number(org, FnbOrder, "number", "ORD", timezone.localdate().year), kind=kind, table=table,
                                reservation=reservation, source=source, guests=max(1, int(guests or 1)), note=(note or "")[:250],
                                shift=current_shift(outlet), opened_by=user if getattr(user, "pk", None) else None)
    return o


@transaction.atomic
def add_line(order, item, qty=1, note=""):
    _open_check(order)
    if item.outlet_id != order.outlet_id:
        raise DomainError("That item is not on this outlet's menu.")
    if not item.available:
        raise DomainError(f"{item.name} is not available right now.")
    qty = int(qty or 0)
    if qty <= 0:
        raise DomainError("Quantity must be at least 1.")
    FnbOrderLine.objects.create(organization=order.organization, order=order, item=item, name=item.name, qty=qty, price=item.price, note=(note or "")[:200],
                                station=item.category.station if item.category_id else "kitchen")
    return recalc(order)


@transaction.atomic
def send_to_kitchen(order):
    _open_check(order)
    n = order.lines.filter(status="new").update(status="sent", sent_at=timezone.now())
    if not n:
        raise DomainError("Nothing new to send.")
    return n


@transaction.atomic
def set_line_status(line, status):
    if status not in ("preparing", "ready", "served"):
        raise DomainError("Status must be preparing, ready or served.")
    if line.status in ("new", "void"):
        raise DomainError("Send the order to the kitchen first." if line.status == "new" else "This line was cancelled.")
    line.status = status
    line.save(update_fields=["status"])
    return line


@transaction.atomic
def void_line(line, reason, user=None):
    _open_check(line.order)
    if line.status != "new" and not (reason or "").strip():
        raise DomainError("Write the reason for cancelling a line already sent to the kitchen.")
    line.status = "void"
    line.save(update_fields=["status"])
    record_audit(user, "fnb.void_line", line.order, line=line.name, reason=reason or "")
    return recalc(line.order)


@transaction.atomic
def set_discount(order, amount, reason, user=None):
    _open_check(order)
    amount = D(amount)
    if amount < 0 or amount > order.subtotal + order.service_charge:
        raise DomainError("The discount cannot be more than the bill.")
    if amount > 0 and not (reason or "").strip():
        raise DomainError("Write the reason for the discount.")
    order.discount = amount
    order.save(update_fields=["discount"])
    record_audit(user, "fnb.discount", order, amount=str(amount), reason=reason or "")
    return recalc(order)


def _consume_stock(order, user, day):
    """Selling a dish takes its recipe quantities out of the outlet's store (company-run outlets only)."""
    if order.outlet.operator_type != "owner" or order.outlet.warehouse_id is None:
        return []
    from apps.procurement import services as ps
    from apps.procurement.models import StockLevel
    used, short = {}, []
    for l in order.lines.exclude(status="void").select_related("item"):
        rec = Recipe.objects.filter(item_id=l.item_id).first() if l.item_id else None
        if rec is None:
            continue
        for rl in rec.lines.select_related("stock_item"):
            used[rl.stock_item_id] = used.get(rl.stock_item_id, Decimal("0")) + rl.qty * l.qty / (rec.portions or 1)
    from apps.procurement.models import StockItem
    for sid, qty in used.items():
        it = StockItem.objects.get(pk=sid)
        lv = StockLevel.objects.filter(item=it, warehouse=order.outlet.warehouse).first()
        have = lv.qty if lv else Decimal("0")
        take = min(qty.quantize(Decimal("0.001")), have)
        if take < qty.quantize(Decimal("0.001")):
            short.append(it.name)
        if take > 0:
            ps.issue_stock(it, take, day, reason=f"{order.number} {order.outlet.name}"[:100], expense_key="cost_of_goods_sold", user=user, warehouse=order.outlet.warehouse,
                           purpose="fnb", event="stock.cogs")
    return short


@transaction.atomic
def pay(order, tenders, user=None, tip=0, day=None, fiscal_ref=""):
    """Settle an order with one or more tenders (cash, card, mobile, room). The tenders must add up to the bill."""
    from apps.hotel import services as hs
    _open_check(order)
    order = FnbOrder.objects.select_for_update().get(pk=order.pk)
    day = day or timezone.localdate()
    if order.outlet.fiscal_mode == "manual" and not (fiscal_ref or "").strip():
        raise DomainError("Type the receipt number printed by the fiscal machine.")
    if order.lines.exclude(status="void").count() == 0:
        raise DomainError("The order has no items.")
    recalc(order)
    tenders = [t for t in (tenders or []) if D(t.get("amount")) > 0]
    if not tenders:
        raise DomainError("Enter how the guest pays.")
    if sum((D(t["amount"]) for t in tenders), Decimal("0")).quantize(Q2) != order.total:
        raise DomainError(f"The payments must add up to the bill ({order.total}).")
    owner = order.outlet.operator_type == "owner"
    for t in tenders:
        m = t.get("method")
        amt = D(t["amount"]).quantize(Q2)
        if m not in ("cash", "card", "mobile", "room"):
            raise DomainError("Payment method must be cash, card, mobile or room.")
        p = FnbPayment(organization=order.organization, order=order, method=m, amount=amt, reference=(t.get("reference") or "")[:80])
        if owner:   # the company's own outlet: the sale is the company's revenue
            if m == "room":
                res = order.reservation
                if res is None:
                    raise DomainError("Choose the guest's room for a room charge.")
                p.charge = hs.add_charge(res, "food_beverage", f"{order.outlet.name} {order.number}", amt, day, user)
            else:
                p.sale = hs.record_outlet_sale(order.outlet, amt, MAP_METHOD[m], day, f"{order.number}", user)
        elif m == "room":
            raise DomainError("A room charge is only possible at outlets run by the company.")
        p.save()
    order.status, order.paid_at, order.tip = FnbOrder.Status.PAID, timezone.now(), D(tip).quantize(Q2)
    order.shift = order.shift or current_shift(order.outlet)
    order.fiscal_ref = (fiscal_ref or "")[:60]
    order.receipt_no = next_number(order.organization, FnbOrder, "receipt_no", f"R{order.outlet.code}"[:12], day.year)     # gap-free per outlet and year
    order.save(update_fields=["status", "paid_at", "tip", "shift", "fiscal_ref", "receipt_no"])
    short = _consume_stock(order, user, day)
    record_audit(user, "fnb.pay", order, number=order.number, total=str(order.total))
    order.stock_short = short
    return order


@transaction.atomic
def void_order(order, reason, user=None):
    _open_check(order)
    if not (reason or "").strip():
        raise DomainError("Write the reason.")
    order.status = FnbOrder.Status.VOID
    order.note = (order.note + " | VOID: " + reason)[:250]
    order.save(update_fields=["status", "note"])
    order.lines.update(status="void")
    record_audit(user, "fnb.void_order", order, reason=reason)
    return order


@transaction.atomic
def open_shift(outlet, user, opening_float=0):
    if current_shift(outlet):
        raise DomainError("A shift is already open for this outlet.")
    return OutletShift.objects.create(organization=outlet.organization, outlet=outlet, opened_by=user, opening_float=D(opening_float))


@transaction.atomic
def close_shift(shift, counted_cash, note="", user=None):
    if shift.closed_at:
        raise DomainError("This shift is already closed.")
    if shift.orders.filter(status="open").exists():
        raise DomainError("Some orders are still open. Settle or cancel them before closing the shift.")
    cash = FnbPayment.objects.filter(order__shift=shift, method="cash").aggregate(s=Sum("amount"))["s"] or Decimal("0")
    shift.expected_cash = (shift.opening_float + cash).quantize(Q2)
    shift.counted_cash = D(counted_cash).quantize(Q2)
    shift.variance = shift.counted_cash - shift.expected_cash
    shift.closed_at, shift.note = timezone.now(), (note or "")[:300]
    shift.save()
    record_audit(user, "fnb.shift_close", shift, variance=str(shift.variance))
    return shift


def shift_summary(shift):
    pay = {r["method"]: r["s"] for r in FnbPayment.objects.filter(order__shift=shift).values("method").annotate(s=Sum("amount"))}
    tips = FnbOrder.objects.filter(shift=shift, status="paid").aggregate(s=Sum("tip"))["s"] or 0
    return {"payments": pay, "tips": tips, "orders": shift.orders.filter(status="paid").count(), "expected_cash": (shift.opening_float + (pay.get("cash") or 0))}


# ---- landlord agreement: rent follows turnover -------------------------------------------------------------------------------
def months_in(start, end):
    return max(1, round(((end - start).days + 1) / 30))


def calc_rent(terms, gross, start, end):
    """(rent due, fees due) for a period. Fixed = the lease rent; percent = % of turnover (not below the guarantee); greater = the higher of the two."""
    m = months_in(start, end)
    fixed = (terms.outlet.lease.monthly_rent * m) if terms.outlet.lease_id else Decimal("0")
    pct = (D(gross) * terms.percent_rate / 100)
    floor = terms.min_guarantee * m
    if terms.rent_model == "fixed":
        rent = fixed
    elif terms.rent_model == "percent":
        rent = max(pct, floor)
    else:
        rent = max(fixed, pct, floor)
    fees = terms.software_fee * m + D(gross) * terms.revenue_share_pct / 100
    return rent.quantize(Q2), fees.quantize(Q2)


@transaction.atomic
def declare_sales(outlet, start, end, gross, user=None, note=""):
    if outlet.operator_type == "owner":
        raise DomainError("Sales declarations are for outlets run by a tenant or concession holder.")
    terms = LeaseFnbTerms.objects.filter(outlet=outlet).first()
    if terms is None:
        raise DomainError("This outlet has no food & beverage terms yet. Ask the landlord to complete the agreement.")
    if end < start:
        raise DomainError("The end date is before the start date.")
    if D(gross) < 0:
        raise DomainError("Sales cannot be negative.")
    if SalesDeclaration.objects.filter(outlet=outlet, period_start__lte=end, period_end__gte=start).exclude(status="disputed").exists():
        raise DomainError("Sales for these dates were already declared.")
    rent, fees = calc_rent(terms, gross, start, end)
    return SalesDeclaration.objects.create(organization=outlet.organization, outlet=outlet, period_start=start, period_end=end, gross_sales=D(gross),
                                           note=(note or "")[:300], declared_by=user if getattr(user, "pk", None) else None, rent_due=rent, fees_due=fees)


def licence_alerts(org, days=30):
    today = timezone.localdate()
    out = []
    for t in LeaseFnbTerms.objects.filter(organization=org).select_related("outlet"):
        for label, d in (("Licence", t.licence_expiry), ("Insurance", t.insurance_expiry)):
            if d and d <= today + timedelta(days=days):
                out.append({"outlet": t.outlet.name, "outlet_id": t.outlet_id, "what": label, "date": d, "expired": d < today, "days": (d - today).days})
    return sorted(out, key=lambda x: x["date"])


def report(outlet, start, end):
    """Sales by day, by item and by payment method for an outlet and period."""
    paid = FnbOrder.objects.filter(outlet=outlet, status="paid", paid_at__date__gte=start, paid_at__date__lte=end)
    by_day = {}
    for o in paid:
        k = str(timezone.localtime(o.paid_at).date())
        r = by_day.setdefault(k, {"date": k, "orders": 0, "sales": Decimal("0"), "tips": Decimal("0")})
        r["orders"] += 1
        r["sales"] += o.total
        r["tips"] += o.tip
    items = (FnbOrderLine.objects.filter(order__in=paid).exclude(status="void").values("name").annotate(qty=Sum("qty"), n=Count("id")).order_by("-qty")[:15])
    meth = FnbPayment.objects.filter(order__in=paid).values("method").annotate(s=Sum("amount"))
    total = sum((r["sales"] for r in by_day.values()), Decimal("0"))
    return {"total": total, "orders": paid.count(), "average": (total / paid.count()).quantize(Q2) if paid.count() else 0,
            "by_day": sorted(by_day.values(), key=lambda r: r["date"]), "top_items": list(items), "by_method": {m["method"]: m["s"] for m in meth},
            "tips": sum((r["tips"] for r in by_day.values()), Decimal("0")), "voids": FnbOrder.objects.filter(outlet=outlet, status="void", opened_at__date__gte=start, opened_at__date__lte=end).count()}


# ---- receipts (fiscal-ready) -------------------------------------------------------------------------------------------------
@transaction.atomic
def receipt(order, user=None):
    """The data for a printed receipt. The first print is the original; every later print says COPY and is counted."""
    from apps.accounting.tax import price_split
    if order.status != FnbOrder.Status.PAID:
        raise DomainError("Only a paid order has a receipt.")
    org, o = order.organization, order.outlet
    day = timezone.localtime(order.paid_at).date()
    net, tax, rate = price_split(org, order.total, day, applicable=o.operator_type == "owner")
    copy = order.printed_count > 0
    order.printed_count += 1
    order.save(update_fields=["printed_count"])
    if copy:
        record_audit(user, "fnb.receipt_copy", order, receipt=order.receipt_no)
    return {"company": org.name, "tin": getattr(org, "tin", "") or "", "outlet": o.name, "hours": o.opening_hours, "receipt_no": order.receipt_no, "fiscal_ref": order.fiscal_ref,
            "fiscal_mode": o.fiscal_mode, "order": order.number, "date": order.paid_at, "table": order.table.code if order.table_id else "", "kind": order.kind, "copy": copy, "copies": order.printed_count,
            "lines": [{"name": l.name, "qty": l.qty, "price": l.price, "total": l.price * l.qty} for l in order.lines.exclude(status="void")],
            "subtotal": order.subtotal, "service_charge": order.service_charge, "discount": order.discount, "total": order.total, "net": net, "tax": tax, "tax_rate": rate,
            "tip": order.tip, "payments": [{"method": p.method, "amount": p.amount} for p in order.payments.all()]}


# ---- offline tills ------------------------------------------------------------------------------------------------------------
def sync_offline(outlet, user, batch):
    """Orders taken while the till had no connection. Each carries a client_ref, so sending the same batch twice never doubles a sale.
    batch: [{client_ref, kind, table (id or None), table_code, guests, note, paid_at (ISO), tip, fiscal_ref, lines:[{item, qty, note}], tenders:[{method, amount}]}]"""
    from datetime import datetime
    results = []
    for b in batch or []:
        ref = (b.get("client_ref") or "").strip()[:60]
        if not ref:
            results.append({"client_ref": ref, "ok": False, "error": "Missing reference."})
            continue
        old = FnbOrder.objects.filter(organization=outlet.organization, client_ref=ref).first()
        if old:
            results.append({"client_ref": ref, "ok": True, "number": old.number, "receipt_no": old.receipt_no, "duplicate": True})
            continue
        try:
            with transaction.atomic():
                table = DiningTable.objects.filter(organization=outlet.organization, outlet=outlet, pk=b.get("table")).first() if b.get("table") else None
                if table and FnbOrder.objects.filter(outlet=outlet, table=table, status="open").exists():
                    table = None                                                       # the table was reused meanwhile: keep the sale, drop the table link
                note = (b.get("note") or "")[:200] + (f" (table {b.get('table_code')})" if b.get("table_code") and table is None else "")
                o = open_order(outlet, user, b.get("kind") or "takeaway", table, None, b.get("guests", 1), note)
                for l in b.get("lines") or []:
                    it = MenuItem.objects.filter(organization=outlet.organization, outlet=outlet, pk=l.get("item")).first()
                    if it is None:
                        raise DomainError("An item on this order is no longer on the menu.")
                    FnbOrderLine.objects.create(organization=outlet.organization, order=o, item=it, name=it.name, qty=int(l.get("qty") or 1), price=it.price, note=(l.get("note") or "")[:200],
                                                station=it.category.station if it.category_id else "kitchen", status="served")
                recalc(o)
                o.client_ref = ref
                o.save(update_fields=["client_ref"])
                day = timezone.localdate()
                if b.get("paid_at"):
                    try:
                        day = datetime.fromisoformat(str(b["paid_at"]).replace("Z", "+00:00")).date()
                    except ValueError:
                        pass
                if b.get("tenders"):
                    o = pay(o, b["tenders"], user, b.get("tip", 0), day, b.get("fiscal_ref", ""))
                results.append({"client_ref": ref, "ok": True, "number": o.number, "receipt_no": o.receipt_no})
        except DomainError as e:
            results.append({"client_ref": ref, "ok": False, "error": str(e.detail if hasattr(e, "detail") else e)})
    return results


# ---- rent invoice from a declaration -----------------------------------------------------------------------------------------
@transaction.atomic
def invoice_declaration(decl, user=None, on=None):
    """Invoice what the declared sales add on top of the lease's regular monthly invoices: the turnover top-up (rent due minus the lease rent already billed
    for the months covered) and the fees (software fee, revenue share)."""
    from apps.billing import services as bs
    if decl.status != "accepted":
        raise DomainError("Accept the declaration before invoicing it.")
    if decl.invoice_id:
        raise DomainError("This declaration was already invoiced.")
    o = decl.outlet
    if not o.lease_id:
        raise DomainError("The outlet has no lease to invoice.")
    on = on or timezone.localdate()
    lease = o.lease
    base = lease.monthly_rent * months_in(decl.period_start, decl.period_end)
    topup = max(Decimal("0"), decl.rent_due - base).quantize(Q2)
    fees = decl.fees_due
    lines = []
    if topup > 0:
        lines.append({"description": f"Turnover rent {decl.period_start} to {decl.period_end} (sales {decl.gross_sales}) above lease rent", "amount": topup, "account_key": "rental_income"})
    if fees > 0:
        lines.append({"description": f"Software fee and revenue share {decl.period_start} to {decl.period_end}", "amount": fees, "account_key": "other_revenue"})
    if not lines:
        raise DomainError("Nothing extra to invoice: the lease rent already billed covers this period.")
    inv = bs.create_invoice(org=decl.organization, tenant=lease.tenant, issue_date=on, due_date=on + timedelta(days=lease.grace_days), lines=lines, lease=lease,
                            memo=f"Declared sales {decl.period_start} to {decl.period_end}", user=user)
    decl.invoice = inv
    decl.save(update_fields=["invoice"])
    record_audit(user, "fnb.declaration_invoice", decl, invoice=inv.number)
    return inv
