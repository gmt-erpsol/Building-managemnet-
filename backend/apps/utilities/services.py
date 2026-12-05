from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounting.services import D, ZERO
from apps.billing import services as billing
from apps.core.exceptions import DomainError
from apps.core.models import record_audit
from apps.leasing.models import Lease

from .models import Meter, MeterBill, MeterReading, ServiceChargePool, ServiceChargeShare, UtilityCharge

BILLABLE = ("active", "terminated", "expired")


def lease_on(unit, on_date):
    return (Lease.objects.filter(unit=unit, status__in=BILLABLE, start_date__lte=on_date, end_date__gte=on_date)
            .exclude(status="terminated", terminated_at__lt=on_date).order_by("-start_date").first())


@transaction.atomic
def record_reading(meter: Meter, date, reading, user=None, note="") -> MeterReading:
    """Meter readings must move forward in time and (unless the meter was replaced) in value."""
    meter = Meter.objects.select_for_update().get(pk=meter.pk)
    reading = Decimal(str(reading))
    if reading < 0:
        raise DomainError("A reading cannot be negative.")
    last = meter.readings.order_by("-date", "-id").first()
    if last and date <= last.date:
        raise DomainError(f"A reading dated {last.date} already exists. New readings must be later than the last one.")
    if last and reading < last.reading:
        raise DomainError(f"Reading {reading} is lower than the previous reading {last.reading}. "
                          "If the meter was replaced, record the new meter as a new meter.")
    consumption = (reading - last.reading) if last else Decimal("0")
    covered = None
    if last:                              # a utility bill already charged the tenant for part of the time since the last reading
        covered = meter.bills.filter(period_start__lte=date, period_end__gt=last.date).order_by("period_end").first()
    if covered:
        note = (note + " " if note else "") + f"No charge from this reading: {covered.period_start} to {covered.period_end} was billed from a utility bill."
    r = MeterReading.objects.create(organization=meter.organization, meter=meter, date=date, reading=reading,
                                    consumption=consumption, note=note, recorded_by=user if getattr(user, "pk", None) else None)
    if meter.unit_id and consumption > 0 and meter.rate_per_unit > 0 and not covered:
        lease = lease_on(meter.unit, date)
        if lease:
            UtilityCharge.objects.create(
                organization=meter.organization, reading=r, lease=lease, amount=D(consumption * meter.rate_per_unit),
                description=f"{meter.kind.replace("_", " ").capitalize()} {last.date} to {date}: {consumption.normalize():f} {meter.uom}")
    record_audit(user, "meter.reading", r, meter=meter.code, reading=str(reading))
    return r


@transaction.atomic
def record_bill(meter: Meter, period_start, period_end, amount, user=None, reference="", note="") -> MeterBill:
    """Charge the tenant of the meter's unit exactly `amount` for the period (the utility office bill, instead of readings).
    One bill per meter and period: periods may not overlap other bills, nor a charge already made from readings."""
    meter = Meter.objects.select_for_update().get(pk=meter.pk)
    amount = D(amount)
    if amount <= 0:
        raise DomainError("The bill amount must be greater than zero.")
    if period_end < period_start:
        raise DomainError("The period must end on or after the day it starts.")
    if not meter.unit_id:
        raise DomainError(f"Meter {meter.code} is a common-area meter with no tenant. Record its cost under Shared costs.")
    clash = meter.bills.filter(period_start__lte=period_end, period_end__gte=period_start).first()
    if clash:
        raise DomainError(f"Meter {meter.code} already has a bill for {clash.period_start} to {clash.period_end}.")
    rd = UtilityCharge.objects.filter(reading__meter=meter, reading__date__gte=period_start, reading__date__lte=period_end).select_related("reading").first()
    if rd:
        raise DomainError(f"Meter {meter.code} already has a charge from the reading of {rd.reading.date}, inside this period. Choose another period.")
    lease = lease_on(meter.unit, period_end)
    if not lease:
        raise DomainError(f"Unit {meter.unit.code} has no lease on {period_end}, so there is no tenant to charge.")
    b = MeterBill.objects.create(organization=meter.organization, meter=meter, period_start=period_start, period_end=period_end, amount=amount,
                                 reference=(reference or "").strip(), note=note or "", recorded_by=user if getattr(user, "pk", None) else None)
    ref = f" (bill {b.reference})" if b.reference else ""
    UtilityCharge.objects.create(organization=meter.organization, meter_bill=b, lease=lease, amount=amount,
                                 description=f"{meter.kind.replace('_', ' ').capitalize()} bill {period_start} to {period_end}{ref}")
    record_audit(user, "meter.bill", b, meter=meter.code, amount=str(amount))
    return b


@transaction.atomic
def delete_bill(bill: MeterBill, user=None):
    """A bill entered by mistake can be removed until the tenant has been invoiced for it."""
    bill = MeterBill.objects.select_for_update().get(pk=bill.pk)
    ch = UtilityCharge.objects.filter(meter_bill=bill).first()
    if ch and ch.invoice_id:
        raise DomainError(f"This bill is already on invoice {ch.invoice.number}. Cancel that invoice first.")
    record_audit(user, "meter.bill.delete", bill, meter=bill.meter.code, amount=str(bill.amount))
    if ch:
        ch.delete()
    bill.delete()


def _weights(pool):
    days = (pool.period_end - pool.period_start).days + 1
    out = []
    qs = (Lease.objects.filter(unit__floor__building__property=pool.property, status__in=BILLABLE,
                               start_date__lte=pool.period_end, end_date__gte=pool.period_start)
          .select_related("unit"))
    for l in qs:
        end = l.end_date
        if l.status == "terminated" and l.terminated_at:
            end = min(end, l.terminated_at)
        s, e = max(l.start_date, pool.period_start), min(end, pool.period_end)
        n = (e - s).days + 1
        if n <= 0:
            continue
        w = Decimal(1) if pool.method == "flat" else Decimal(n) / Decimal(days)   # flat: every lease pays the same, whatever its days in the period
        if pool.method == "area":
            w *= l.unit.area_sqm
        out.append((l, w))
    return out


@transaction.atomic
def allocate_pool(pool: ServiceChargePool, user=None) -> ServiceChargePool:
    """Split a shared cost over the leases that occupied the property in the period (pro-rated by days, and
    by area when method=area; "flat" ignores days and area, so every lease pays the same). The shares always add up to exactly the pool total."""
    pool = ServiceChargePool.objects.select_for_update().get(pk=pool.pk)
    if pool.status != ServiceChargePool.Status.DRAFT:
        raise DomainError("This pool has already been allocated.")
    ws = _weights(pool)
    if not ws:
        raise DomainError("No leases overlap this period at this property, so there is nobody to charge.")
    total_w = sum(w for _, w in ws)
    left = D(pool.total_cost)
    for i, (l, w) in enumerate(ws):
        share = left if i == len(ws) - 1 else D(pool.total_cost * w / total_w)
        left -= share
        if share > 0:
            ServiceChargeShare.objects.create(organization=pool.organization, pool=pool, lease=l, amount=share)
    pool.status = ServiceChargePool.Status.ALLOCATED
    pool.allocated_at = timezone.now()
    pool.save(update_fields=["status", "allocated_at"])
    record_audit(user, "service_charge.allocate", pool, total=str(pool.total_cost), leases=len(ws))
    return pool


@transaction.atomic
def bill_recoveries(org, as_of, user=None, due_days=15):
    """One invoice per lease for all unbilled utility charges and service-charge shares up to `as_of`.
    All-or-nothing and safe to repeat: items already on an invoice are skipped."""
    per = defaultdict(lambda: {"util": [], "share": []})
    due = UtilityCharge.objects.filter(Q(reading__date__lte=as_of) | Q(meter_bill__period_end__lte=as_of), organization=org, invoice__isnull=True).values_list("pk", flat=True)
    for c in UtilityCharge.objects.select_for_update().filter(pk__in=list(due), invoice__isnull=True):
        per[c.lease_id]["util"].append(c)
    for s in ServiceChargeShare.objects.select_for_update().filter(organization=org, invoice__isnull=True,
                                                                   pool__status="allocated", pool__period_end__lte=as_of):
        per[s.lease_id]["share"].append(s)
    made = []
    for lease_id, g in per.items():
        lease = Lease.objects.select_related("tenant", "unit__floor__building__property").get(pk=lease_id)
        lines = [{"description": c.description, "amount": c.amount, "account_key": "utility_income"} for c in g["util"]]
        lines += [{"description": f"Service charge: {s.pool.name} ({s.pool.period_start} to {s.pool.period_end})",
                   "amount": s.amount, "account_key": "service_charge_income"} for s in g["share"]]
        inv = billing.create_invoice(org=org, tenant=lease.tenant, lease=lease, issue_date=as_of,
                                     due_date=as_of + timedelta(days=due_days), lines=lines, vat=lease.vat_applicable,
                                     memo="Utilities and service-charge recovery", user=user)
        for x in g["util"] + g["share"]:
            type(x).objects.filter(pk=x.pk).update(invoice=inv)
        made.append(inv)
    return made
