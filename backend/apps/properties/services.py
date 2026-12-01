from django.db import transaction

from apps.core.exceptions import DomainError
from apps.core.models import record_audit

from .models import Floor, FloorReclassification, Property, Unit, Usage


@transaction.atomic
def reclassify_floor(floor: Floor, new_usage: str, user, reason: str) -> Floor:
    """Controlled change of a floor's intended usage.
    Refused while any unit on the floor is reserved, under negotiation or occupied,
    so existing tenant contracts are never disrupted."""
    if new_usage not in Usage.values:
        raise DomainError(f"Unknown usage '{new_usage}'.")
    if not reason or not reason.strip():
        raise DomainError("A reason is required to reclassify a floor.")
    if new_usage == floor.intended_usage:
        raise DomainError("Floor already has this usage.")
    blocking = floor.units.filter(status__in=Unit.COMMITTED).count()
    if blocking:
        raise DomainError(f"{blocking} unit(s) on this floor are reserved, under negotiation or occupied; "
                          "terminate or relocate them before reclassifying.")
    old = floor.intended_usage
    floor.intended_usage = new_usage
    floor.save(update_fields=["intended_usage"])
    FloorReclassification.objects.create(
        organization=floor.organization, floor=floor, from_usage=old, to_usage=new_usage,
        reason=reason.strip(), changed_by=user)
    record_audit(user, "floor.reclassify", floor, frm=old, to=new_usage)
    return floor


def stacking_plan(building):
    """Data for the visual building stacking plan: floors top to bottom with unit status counts."""
    floors = []
    for f in building.floors.order_by("-level").prefetch_related("units"):
        counts = {}
        for u in f.units.all():
            counts[u.status] = counts.get(u.status, 0) + 1
        floors.append({
            "id": f.id, "level": f.level, "name": f.name, "usage": f.intended_usage,
            "status": f.status, "unit_count": sum(counts.values()), "unit_status_counts": counts,
        })
    return {"building": building.name, "floors": floors}


def company_site(org) -> Property:
    """The company is the top of the hierarchy (company > building > floor > unit). Older records and ledger reports still carry an internal
    'site' record; every company has exactly one, created on first use and named after the company. Users never manage it."""
    p = Property.objects.filter(organization=org, code="MAIN").first() or Property.objects.filter(organization=org).order_by("id").first()
    if p is None:
        p = Property.objects.create(organization=org, code="MAIN", name=org.name, kind="mixed")
    return p
