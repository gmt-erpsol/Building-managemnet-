"""Generate and clear DEMO data from inside the app (System Administration -> Demo data).

Safety rules: demo data can only be generated into a company that has no business data yet, the company is then flagged
`is_demo`, and only a flagged company can be cleared (after typing a confirmation). A real company that holds real records
can therefore never be wiped from the screen."""
from datetime import date
from io import StringIO

from django.apps import apps
from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError

from apps.accounting.seed import create_fiscal_year, seed_default_chart
from .exceptions import DomainError
from .models import (ApprovalPolicy, ApprovalCase, AuditLog, CustomRole, ModuleEntitlement, Organization, Role, RolePermission, SystemSetting, User,
                     record_audit)

CONFIRM = "CLEAR DEMO DATA"
DEMO_STAFF = ["finance", "buyer", "tech", "store", "leasing", "reception", "hr"]
# the company's own configuration survives a clear
KEEP = {Organization, ModuleEntitlement, User, CustomRole, RolePermission, ApprovalPolicy, ApprovalCase, SystemSetting, AuditLog}
WATCH = [("properties", "Building"), ("leasing", "Tenant"), ("leasing", "Lease"), ("billing", "Invoice"), ("hotel", "Hotel"), ("procurement", "Supplier"),
         ("construction", "Project"), ("accounting", "JournalEntry"), ("assets", "FixedAsset"),
         ("billing", "Payment"), ("hr", "Employee"), ("procurement", "StockItem"), ("procurement", "PurchaseOrder"), ("maintenance", "WorkOrder")]


def counts(org):
    out = {}
    for app, name in WATCH:
        m = apps.get_model(app, name)
        out[name.lower()] = m.objects.filter(organization=org).count()
    return out


def has_data(org):
    return any(counts(org).values())


def status(org):
    c = counts(org)
    data = any(c.values())
    return {"is_demo": org.is_demo, "has_data": data, "counts": c, "can_generate": not data, "can_clear": bool(org.is_demo), "confirm_text": CONFIRM}


def generate(org, actor):
    if has_data(org):
        raise DomainError("This company already holds records. Demo data can only be generated into an empty company.")
    from .management.commands.seed_demo import Command
    try:
        with transaction.atomic():                                        # all or nothing: a failure leaves the company empty
            Command(stdout=StringIO()).handle(org=org, actor=actor)
    except IntegrityError as e:
        raise DomainError(f"Demo data could not be generated: {e}")
    org.is_demo = True
    org.save(update_fields=["is_demo"])
    record_audit(actor, "demo.generate", None, organization=org, counts=counts(org))
    return status(org)


def _org_path(model, seen=None, depth=0):
    """Lookup that reaches the owning company from any model: 'organization_id' or e.g. 'entry__organization_id'."""
    if any(f.name == "organization" for f in model._meta.concrete_fields):
        return "organization_id"
    if depth >= 3:
        return None
    for f in model._meta.concrete_fields:
        if f.is_relation and f.many_to_one and f.related_model is not model:
            sub = _org_path(f.related_model, None, depth + 1)
            if sub:
                return f"{f.name}__{sub}"
    return None


def clear(org, actor, confirm):
    try:
        with transaction.atomic():
            return _clear(org, actor, confirm)
    except (IntegrityError, ProtectedError) as e:
        import re
        m = re.search(r"table '([^']+)'.*?foreign key: ([\w.]+) contains a value '([^']*)' that does not have a corresponding value in ([\w.]+)", str(e), re.S)
        why = f"{m.group(1)} -> {m.group(4)} (via {m.group(2)})" if m else str(e)
        raise DomainError(f"Clear blocked at {why}. Nothing was changed. Detail: {e}")


def _clear(org, actor, confirm):
    if not org.is_demo:
        raise DomainError("Only a company that holds generated demo data can be cleared here. Real companies are never wiped from the screen.")
    if (confirm or "").strip() != CONFIRM:
        raise DomainError(f"Type {CONFIRM} exactly to confirm.")
    using = connection.alias
    # Rows that reach the company only through a parent (invoice lines, journal lines...) are listed FIRST, while the parents still exist;
    # otherwise deleting the parent first would leave them orphaned and the final constraint check would fail.
    joined, direct = [], []
    for model in apps.get_models():
        if model in KEEP or model._meta.proxy or not model._meta.managed:
            continue
        path = _org_path(model)
        if not path:
            continue
        if "__" in path:
            joined.append((model, list(model.objects.filter(**{path: org.id}).values_list("pk", flat=True))))
        else:
            direct.append((model, path))
    for model, pks in joined:
        for i in range(0, len(pks), 500):
            model.objects.filter(pk__in=pks[i:i + 500])._raw_delete(using)
    for model, path in direct:
        model.objects.filter(**{path: org.id})._raw_delete(using)
    # demo logins: the sample staff and every portal login (never the person doing this, never a company administrator)
    names = [n for n in DEMO_STAFF] + [f"{n}.{org.slug}" for n in DEMO_STAFF]
    doomed = User.objects.filter(organization=org).exclude(pk=actor.pk).exclude(role=Role.COMPANY_ADMIN)
    doomed = doomed.filter(username__in=names) | doomed.filter(role__in=[Role.TENANT, Role.HOTEL_GUEST])
    ids = list(doomed.values_list("pk", flat=True))
    AuditLog.objects.filter(user_id__in=ids).update(user=None)          # keep the history, drop the link to a removed login
    User.objects.filter(pk__in=ids).delete()                             # normal delete: also removes group/permission links
    connection.check_constraints()                                       # nothing half-deleted: fails (and rolls back) if a link was missed
    seed_default_chart(org)
    from apps.construction.seed import seed_default_cost_codes
    seed_default_cost_codes(org)
    create_fiscal_year(org, date(date.today().year, 1, 1), f"FY{date.today().year}")
    org.is_demo = False
    org.save(update_fields=["is_demo"])
    record_audit(actor, "demo.clear", None, organization=org)
    return status(org)
