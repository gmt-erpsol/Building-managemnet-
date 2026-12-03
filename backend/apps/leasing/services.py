from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.accounting.services import D
from apps.core.dates import add_months
from apps.core.exceptions import DomainError
from apps.core.models import Organization, record_audit
from apps.properties.models import Unit

from .models import Lease, RentScheduleItem, Tenant

STEP = {"monthly": 1, "quarterly": 3, "annual": 12}      # built-in frequencies; a company's own frequency carries its months (core/options.py)


def build_schedule(lease: Lease):
    """Rent schedule: periods anchored at rent commencement; escalation applied every N elapsed months;
    rent-free months zero the rent (service charge still applies); a partial final period is pro-rated."""
    from apps.core.options import months_for
    step = months_for(lease.organization, "payment_frequency", lease.payment_frequency, STEP)
    items, i = [], 0
    while True:
        ps = add_months(lease.rent_commencement_date, i * step)
        if ps > lease.end_date:
            break
        full_end = add_months(lease.rent_commencement_date, (i + 1) * step) - timedelta(days=1)
        pe = min(full_end, lease.end_date)
        frac = Decimal((pe - ps).days + 1) / Decimal((full_end - ps).days + 1)
        elapsed = i * step
        idx = elapsed // lease.escalation_months if lease.escalation_months else 0
        rent = lease.monthly_rent * step * ((Decimal(1) + lease.escalation_percent / 100) ** idx) * frac
        free_in_period = max(0, min(elapsed + step, lease.rent_free_months) - elapsed)       # months of this period that are rent-free
        if free_in_period:
            rent = rent * Decimal(step - free_in_period) / Decimal(step)
        items.append(RentScheduleItem(organization=lease.organization, lease=lease, period_start=ps, period_end=pe,
                                      due_date=ps, rent_amount=D(rent), service_amount=D(lease.service_charge * step * frac)))
        i += 1
    return items


def has_overlap(lease: Lease) -> bool:
    return Lease.objects.filter(organization=lease.organization, unit=lease.unit, status=Lease.Status.ACTIVE,
                                start_date__lte=lease.end_date, end_date__gte=lease.start_date
                                ).exclude(pk=lease.pk).exists()


@transaction.atomic
def activate_lease(lease: Lease, user=None) -> Lease:
    Organization.objects.select_for_update().get(pk=lease.organization_id)
    lease = Lease.objects.select_related("tenant", "unit").get(pk=lease.pk)
    if lease.status != Lease.Status.DRAFT:
        raise DomainError("Only draft leases can be activated.")
    if lease.tenant.status != Tenant.Status.APPROVED:
        raise DomainError("The tenant must be approved before a lease can be activated.")
    if lease.unit.organization_id != lease.organization_id:
        raise DomainError("Unit belongs to another organization.")
    if not (lease.start_date <= lease.rent_commencement_date <= lease.end_date):
        raise DomainError("Rent commencement must fall within the lease term.")
    if has_overlap(lease):
        raise DomainError("This unit already has an active lease overlapping these dates.")
    okay = {Unit.Status.AVAILABLE, Unit.Status.RESERVED, Unit.Status.NEGOTIATION}
    if lease.unit.status not in okay:
        predecessor = lease.renewal_of_id and lease.renewal_of.status == Lease.Status.ACTIVE
        if not (lease.unit.status == Unit.Status.OCCUPIED and predecessor):
            raise DomainError(f"Unit is not available (status: {lease.unit.status}).")
    RentScheduleItem.objects.bulk_create(build_schedule(lease))
    lease.unit.status = Unit.Status.OCCUPIED
    lease.unit.save(update_fields=["status"])
    lease.status = Lease.Status.ACTIVE
    lease.activated_at = timezone.now()
    lease.save(update_fields=["status", "activated_at"])
    record_audit(user, "lease.activate", lease)
    return lease


def _free_unit_if_unleased(lease):
    still = Lease.objects.filter(unit=lease.unit, status=Lease.Status.ACTIVE).exclude(pk=lease.pk).exists()
    if not still and lease.unit.status == Unit.Status.OCCUPIED:
        lease.unit.status = Unit.Status.AVAILABLE
        lease.unit.save(update_fields=["status"])


@transaction.atomic
def terminate_lease(lease: Lease, on, reason, user=None) -> Lease:
    lease = Lease.objects.select_related("unit").get(pk=lease.pk)
    if lease.status != Lease.Status.ACTIVE:
        raise DomainError("Only active leases can be terminated.")
    if not reason or not reason.strip():
        raise DomainError("A termination reason is required.")
    lease.schedule.filter(invoice__isnull=True, period_start__gt=on).delete()  # unbilled future periods only
    for it in lease.schedule.filter(invoice__isnull=True, period_start__lte=on, period_end__gt=on):   # the period the lease ends in: charge only the days used
        days_all, days_used = (it.period_end - it.period_start).days + 1, (on - it.period_start).days + 1
        f = Decimal(days_used) / Decimal(days_all)
        it.rent_amount, it.service_amount, it.period_end = D(it.rent_amount * f), D(it.service_amount * f), on
        it.save(update_fields=["rent_amount", "service_amount", "period_end"])
    lease.status, lease.terminated_at, lease.termination_reason = Lease.Status.TERMINATED, on, reason.strip()
    lease.save(update_fields=["status", "terminated_at", "termination_reason"])
    if on <= timezone.localdate():
        _free_unit_if_unleased(lease)                          # a future termination date frees the unit on that day (see expire_leases)
    held = lease.deposit_received - lease.deposit_settled
    record_audit(user, "lease.terminate", lease, reason=reason, deposit_held=str(held))
    lease.deposit_warning = f"A security deposit of {held} is still held for this lease. Settle it (refund, arrears, deductions)." if held > 0 else ""
    return lease


@transaction.atomic
def renew_lease(lease: Lease, new_end, monthly_rent=None, user=None) -> Lease:
    from apps.core.numbering import next_number
    lease = Lease.objects.get(pk=lease.pk)
    if lease.status != Lease.Status.ACTIVE:
        raise DomainError("Only active leases can be renewed.")
    start = lease.end_date + timedelta(days=1)
    if new_end <= start:
        raise DomainError("New end date must be after the renewal start date.")
    new = Lease(organization=lease.organization, tenant=lease.tenant, unit=lease.unit, start_date=start,
                end_date=new_end, rent_commencement_date=start, monthly_rent=monthly_rent or lease.monthly_rent,
                service_charge=lease.service_charge, security_deposit=lease.security_deposit,
                payment_frequency=lease.payment_frequency, grace_days=lease.grace_days,
                escalation_percent=lease.escalation_percent, escalation_months=lease.escalation_months,
                vat_applicable=lease.vat_applicable, renewal_of=lease,
                contract_no=next_number(lease.organization, Lease, "contract_no", "LS", start.year))
    new.save()
    record_audit(user, "lease.renew", new, renewal_of=lease.pk)
    return new


@transaction.atomic
def expire_leases(org, as_of) -> int:
    n = 0
    for lease in Lease.objects.filter(organization=org, status=Lease.Status.ACTIVE, end_date__lt=as_of).select_related("unit"):
        lease.status = Lease.Status.EXPIRED
        lease.save(update_fields=["status"])
        _free_unit_if_unleased(lease)
        n += 1
    for lease in Lease.objects.filter(organization=org, status=Lease.Status.TERMINATED, terminated_at__lte=as_of, unit__status=Unit.Status.OCCUPIED).select_related("unit"):
        _free_unit_if_unleased(lease)                          # terminated with a future date: the unit is free once that day has come
    return n
