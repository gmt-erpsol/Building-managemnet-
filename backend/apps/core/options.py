"""Pick-lists a company can extend with "Add new" (unit type, billing frequency, tenant type ...).

Only lists that describe things are open. Lists the software reasons about (statuses, payment methods, depreciation methods ...) stay fixed,
because a new value there would have no behaviour behind it. Billing frequency is open because a new frequency only needs its length in months."""
from django.utils.text import slugify
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .exceptions import DomainError
from .models import PORTAL_ROLES, CustomOption, record_audit

# group -> (model label, field, builtin choices getter, maximum stored length, needs months)
GROUPS = {
    "unit_type": ("properties.unit", "unit_type", lambda: _choices("properties", "Unit", "UnitType"), 20, False),
    "tenant_kind": ("leasing.tenant", "kind", lambda: _choices("leasing", "Tenant", "Kind"), 20, False),
    "payment_frequency": ("leasing.lease", "payment_frequency", lambda: _choices("leasing", "Lease", "Frequency"), 30, True),
    "property_kind": ("properties.property", "kind", lambda: _choices("properties", "Property", "Kind"), 20, False),
    "outlet_kind": ("hotel.outlet", "kind", lambda: _choices("hotel", "Outlet", "Kind"), 30, False),
    "meter_kind": ("utilities.meter", "kind", lambda: _choices("utilities", "Meter", "Kind"), 30, False),
    "work_category": ("maintenance.workorder", "category", lambda: _choices("maintenance", "WorkOrder", "Category"), 30, False),
}
# (model label, field) -> group, used by every serializer to accept a built-in or the company's own value
OPEN_FIELDS = {(m, f): g for g, (m, f, *_rest) in GROUPS.items()}
OPEN_FIELDS[("maintenance.preventivetask", "category")] = "work_category"


def _choices(app, model, enum):
    from django.apps import apps
    return list(getattr(apps.get_model(app, model), enum).choices)


def builtin(group):
    return [(str(v), str(l)) for v, l in GROUPS[group][2]()]


def allowed(org, group, value):
    return value in {v for v, _ in builtin(group)} or CustomOption.objects.filter(organization=org, group=group, value=value).exists()


def months_for(org, group, value, builtin_map=None):
    """Length in months of a billing frequency (built-in or the company's own)."""
    if builtin_map and value in builtin_map:
        return builtin_map[value]
    o = CustomOption.objects.filter(organization=org, group=group, value=value).first()
    if o is None or not o.months:
        raise DomainError(f"Unknown billing frequency '{value}'.")
    return o.months


def check_open_fields(serializer, data):
    """Called by OrgModelSerializer: a value for an open pick-list must be built in or added by this company."""
    model = getattr(getattr(serializer, "Meta", None), "model", None)
    user = getattr(serializer.context.get("request"), "user", None)
    if model is None or user is None or not user.organization_id:
        return
    label = model._meta.label_lower
    for (m, f), g in OPEN_FIELDS.items():
        v = data.get(f)
        if m == label and v not in (None, "") and not allowed(user.organization, g, v):
            raise serializers.ValidationError({f: f"'{v}' is not one of the choices. Use Add new to create it first."})


def _staff_only(user):
    return user.organization_id and user.role not in PORTAL_ROLES


class OptionList(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        g = request.query_params.get("group", "")
        if g not in GROUPS or not _staff_only(request.user):
            return Response([])
        org = request.user.organization
        out = [{"value": v, "label": l, "builtin": True, "months": None} for v, l in builtin(g)]
        out += [{"id": o.id, "value": o.value, "label": o.label, "builtin": False, "months": o.months} for o in CustomOption.objects.filter(organization=org, group=g)]
        return Response(out)

    def post(self, request):
        if not _staff_only(request.user):
            raise DomainError("Only company staff can add choices.")
        g = request.data.get("group", "")
        if g not in GROUPS:
            raise DomainError("This list cannot be extended.")
        label = (request.data.get("label") or "").strip()
        if not label:
            raise DomainError("Type the name of the new choice.")
        maxlen, needs_months = GROUPS[g][3], GROUPS[g][4]
        value = slugify(label).replace("-", "_")[:maxlen]
        if not value:
            raise DomainError("Use letters or numbers in the name.")
        months = None
        if needs_months:
            try:
                months = int(request.data.get("months"))
            except (TypeError, ValueError):
                raise DomainError("Say how many months one period lasts (for example 2 or 6).")
            if not 1 <= months <= 120:
                raise DomainError("A period must last between 1 and 120 months.")
        org = request.user.organization
        for v, l in builtin(g):
            if v == value or l.lower() == label.lower():
                return Response({"value": v, "label": l, "builtin": True, "months": None})     # already there: just use it
        o, created = CustomOption.objects.get_or_create(organization=org, group=g, value=value, defaults={"label": label[:120], "months": months})
        if created:
            record_audit(request.user, "option.add", None, organization=org, group=g, value=value)
        return Response({"id": o.id, "value": o.value, "label": o.label, "builtin": False, "months": o.months}, status=201 if created else 200)


class OptionDetail(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, pk):
        from django.apps import apps
        from .users_admin import IsCompanyAdmin
        if not IsCompanyAdmin().has_permission(request, self):
            raise DomainError("Only the company administrator can remove a choice.")
        o = CustomOption.objects.filter(pk=pk, organization=request.user.organization).first()
        if o is None:
            raise DomainError("Choice not found.")
        m, f, *_ = GROUPS[o.group]
        used = any(apps.get_model(m).objects.filter(organization=request.user.organization, **{f: o.value}).exists() for m in {m, *[k[0] for k, g in OPEN_FIELDS.items() if g == o.group]})
        if used:
            raise DomainError("This choice is already used by saved records, so it cannot be removed.")
        o.delete()
        return Response(status=204)
