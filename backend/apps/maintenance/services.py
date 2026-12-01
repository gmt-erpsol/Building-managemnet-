from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.accounting import rules
from apps.accounting import services as acc
from apps.accounting.services import D, ZERO
from apps.billing import services as billing
from apps.core.exceptions import DomainError
from apps.core.models import Role, User, record_audit
from apps.core.numbering import next_number
from apps.utilities.services import lease_on

from .models import PreventiveTask, WorkOrder

S = WorkOrder.Status


@transaction.atomic
def create_work_order(*, org, property, title, unit=None, description="", category="other", priority="normal",
                      channel="staff", user=None, due_date=None, charge_tenant=False, recharge_amount=0) -> WorkOrder:
    if property.organization_id != org.id or (unit and unit.organization_id != org.id):
        raise DomainError("Invalid property or unit.")
    if unit and unit.floor.building.property_id != property.id:
        raise DomainError("That unit does not belong to the chosen property.")
    if charge_tenant and not unit:
        raise DomainError("Choose the unit to re-bill a tenant.")
    wo = WorkOrder.objects.create(
        organization=org, number=next_number(org, WorkOrder, "number", "WO", timezone.localdate().year), property=property,
        unit=unit, title=title, description=description, category=category, priority=priority, channel=channel,
        requested_by=user if getattr(user, "pk", None) else None, due_date=due_date, charge_tenant=charge_tenant,
        recharge_amount=D(recharge_amount))
    record_audit(user, "workorder.create", wo, number=wo.number)
    return wo


def _locked(wo):
    return WorkOrder.objects.select_for_update().get(pk=wo.pk)


@transaction.atomic
def assign(wo, assignee, user=None):
    wo = _locked(wo)
    if wo.status not in (S.OPEN, S.ASSIGNED):
        raise DomainError("Only open work orders can be assigned.")
    if assignee.organization_id != wo.organization_id or assignee.role not in (Role.MAINTENANCE_TECHNICIAN, Role.MAINTENANCE_MANAGER):
        raise DomainError("Choose a maintenance technician or manager from your organization.")
    wo.assigned_to, wo.status = assignee, S.ASSIGNED
    wo.save(update_fields=["assigned_to", "status"])
    record_audit(user, "workorder.assign", wo, to=assignee.username)
    return wo


@transaction.atomic
def start(wo, user=None):
    wo = _locked(wo)
    if wo.status not in (S.OPEN, S.ASSIGNED):
        raise DomainError("This work order cannot be started.")
    wo.status, wo.started_at = S.IN_PROGRESS, timezone.now()
    wo.save(update_fields=["status", "started_at"])
    record_audit(user, "workorder.start", wo)
    return wo


@transaction.atomic
def complete(wo, labor_cost=0, material_cost=0, resolution="", on=None, user=None):
    """Record the cost (Dr maintenance expense / Cr accrued expenses) and, if requested, re-bill the tenant."""
    wo = _locked(wo)
    on = on or timezone.localdate()
    if wo.status not in (S.IN_PROGRESS, S.ASSIGNED, S.OPEN):
        raise DomainError("Only work in progress can be completed.")
    labor, material = D(labor_cost), D(material_cost)
    if labor < 0 or material < 0:
        raise DomainError("Costs cannot be negative.")
    total = labor + material
    je = None
    if total > 0:
        ctx, dims = rules.unit_context(wo.unit) if wo.unit_id else ({}, {})
        dims = {**dims, "property": wo.property}
        je = rules.post_event(wo.organization, "maintenance.workorder", on, [{"role": "amount", "amount": total, "description": wo.number}], ctx=ctx, dims=dims,
                              memo=f"{wo.number} {wo.title}", user=user, source_type="workorder", source_id=wo.pk, idempotency_key=f"wo-{wo.pk}")
    inv = None
    if wo.charge_tenant and wo.recharge_amount > 0:
        lease = lease_on(wo.unit, on)
        if lease is None:
            raise DomainError("There is no lease on this unit to re-bill. Untick 'charge tenant' or set the unit.")
        inv = billing.create_invoice(
            org=wo.organization, tenant=lease.tenant, lease=lease, issue_date=on, due_date=on + timedelta(days=15), vat=lease.vat_applicable,
            lines=[{"description": f"Maintenance {wo.number}: {wo.title}", "amount": wo.recharge_amount, "account_key": "other_revenue"}],
            memo=f"Maintenance re-bill {wo.number}", user=user)
    wo.labor_cost, wo.material_cost, wo.resolution = labor, material, resolution
    wo.status, wo.completed_at, wo.journal, wo.recharge_invoice = S.COMPLETED, timezone.now(), je, inv
    wo.save()
    record_audit(user, "workorder.complete", wo, total=str(total))
    return wo


@transaction.atomic
def close(wo, user=None):
    wo = _locked(wo)
    if wo.status != S.COMPLETED:
        raise DomainError("Only completed work orders can be closed.")
    wo.status = S.CLOSED
    wo.save(update_fields=["status"])
    record_audit(user, "workorder.close", wo)
    return wo


@transaction.atomic
def cancel(wo, user=None):
    wo = _locked(wo)
    if wo.status in (S.COMPLETED, S.CLOSED, S.CANCELLED):
        raise DomainError("This work order can no longer be cancelled.")
    wo.status = S.CANCELLED
    wo.save(update_fields=["status"])
    record_audit(user, "workorder.cancel", wo)
    return wo


@transaction.atomic
def generate_preventive(org, as_of, user=None) -> list:
    """Create one work order per due preventive task and move its next due date past `as_of`. Idempotent."""
    made = []
    for t in PreventiveTask.objects.select_for_update().filter(organization=org, is_active=True, next_due__lte=as_of):
        wo = create_work_order(org=org, property=t.property, unit=t.unit, title=t.title, category=t.category, priority=t.priority,
                               channel="preventive", user=user, due_date=t.next_due)
        n = (as_of - t.next_due).days // t.every_days + 1
        t.next_due = t.next_due + timedelta(days=n * t.every_days)
        t.save(update_fields=["next_due"])
        made.append(wo)
    return made
