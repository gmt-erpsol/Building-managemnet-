from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.core import approvals
from apps.core.exceptions import DomainError
from apps.core.models import Role, record_audit
from apps.core.numbering import next_number

from .models import DEFAULT_APPROVER, Request, RequestEvent, RequestLine, RequestLink

D = lambda v: Decimal(str(v or 0))
OPEN = (Request.Status.APPROVED, Request.Status.PARTLY)


OVERSIGHT_ROLES = {"company_admin", "mall_manager", "finance_manager", "accountant", "auditor", "procurement_officer", "storekeeper"}


def visible_to(user, req):
    """Who may see a request: its requester, the role that decides it, and the oversight roles."""
    return bool(user.is_superuser or user.role in OVERSIGHT_ROLES or req.requester_id == user.pk or approvals.role_key(user) == req.approver_role)


def log(req, action, user=None, note=""):
    RequestEvent.objects.create(organization=req.organization, request=req, action=action, by=user if getattr(user, "pk", None) else None, note=(note or "")[:300])


def total(req):
    return sum((l.qty * l.est_price for l in RequestLine.objects.filter(request=req)), Decimal("0")).quantize(Decimal("0.01"))


@transaction.atomic
def save_request(org, user, data, instance=None):
    """Create or change a draft (or returned) request with its lines."""
    kind = data.get("kind") or (instance.kind if instance else "purchase")
    if kind not in dict(Request._meta.get_field("kind").choices):
        raise DomainError("Choose a request type from the list.")
    title = (data.get("title") or "").strip()
    if len(title) < 3:
        raise DomainError("Give the request a short title (at least 3 letters).")
    lines = data.get("lines") or []
    if instance is not None and instance.status not in (Request.Status.DRAFT, Request.Status.RETURNED):
        raise DomainError("Only a draft or a returned request can be changed.")
    if instance is None:
        req = Request(organization=org, requester=user, number=next_number(org, Request, "number", "REQ", timezone.localdate().year))
    else:
        req = instance
    req.kind, req.title = kind, title
    for f in ("department", "justification", "needed_by", "source"):
        if f in data:
            setattr(req, f, data.get(f) or ("" if f != "needed_by" else None))
    for f in ("outlet", "warehouse", "to_warehouse", "project", "unit"):
        k = f + "_id"
        if f in data or k in data:
            v = data.get(f, data.get(k))
            setattr(req, k, int(v) if v not in (None, "") else None)
    req.save()
    for fk in ("outlet", "warehouse", "to_warehouse", "project", "unit"):
        o = getattr(req, fk)
        if o is not None and o.organization_id != org.id:
            raise DomainError("Invalid reference.")
    if "lines" in data:
        RequestLine.objects.filter(request=req).delete()
        from apps.procurement.models import StockItem
        for l in lines:
            item = StockItem.objects.filter(organization=org, pk=l.get("item")).first() if l.get("item") else None
            qty = D(l.get("qty"))
            if qty <= 0:
                raise DomainError("Every line needs a quantity above zero.")
            desc = (l.get("description") or (item.name if item else "")).strip()
            if not desc:
                raise DomainError("Every line needs a description or a stock item.")
            RequestLine.objects.create(organization=org, request=req, item=item, description=desc[:250], qty=qty, unit=(l.get("unit") or (item.uom if item else ""))[:15],
                                       est_price=D(l.get("est_price")))
    req.amount = total(req)
    req.save(update_fields=["amount"])
    log(req, "created" if instance is None else "edited", user)
    record_audit(user, "request.save", req, number=req.number)
    return req


def resolve_approver(req):
    pol = approvals.policy_for(req.organization, f"request.{req.kind}", req.amount)
    return pol.approver_role if pol else DEFAULT_APPROVER.get(req.kind, "company_admin")


@transaction.atomic
def submit(req, user):
    if req.status not in (Request.Status.DRAFT, Request.Status.RETURNED):
        raise DomainError("This request has already been sent.")
    if not RequestLine.objects.filter(request=req).exists() and req.kind in ("purchase", "material", "transfer", "asset"):
        raise DomainError("Add at least one line before sending.")
    if req.kind in ("material", "transfer") and not req.warehouse_id:
        raise DomainError("Choose the store the goods are taken from.")
    if req.kind == "transfer" and (not req.to_warehouse_id or req.to_warehouse_id == req.warehouse_id):
        raise DomainError("Choose a different store to send the goods to.")
    req.amount = total(req)
    req.approver_role = resolve_approver(req)
    req.status = Request.Status.SUBMITTED
    req.save()
    log(req, "submitted", user, f"to {approvals.role_label(req.organization, req.approver_role)}")
    return req


def _decide_check(req, user):
    if req.status != Request.Status.SUBMITTED:
        raise DomainError("This request is not waiting for a decision.")
    if not approvals.is_approver(user, req.approver_role):
        raise DomainError(f"Only {approvals.role_label(req.organization, req.approver_role)} can decide this request.")
    if req.requester_id == user.pk and user.role != Role.COMPANY_ADMIN:
        raise DomainError("You cannot approve your own request.")


@transaction.atomic
def decide(req, user, outcome, note=""):
    _decide_check(req, user)
    if outcome in ("reject", "return") and not (note or "").strip():
        raise DomainError("Write the reason.")
    req.status = {"approve": Request.Status.APPROVED, "reject": Request.Status.REJECTED, "return": Request.Status.RETURNED}[outcome]
    req.decided_by, req.decided_at, req.decision_note = user, timezone.now(), (note or "")[:300]
    req.save()
    log(req, {"approve": "approved", "reject": "rejected", "return": "returned"}[outcome], user, note)
    return req


@transaction.atomic
def cancel(req, user):
    if req.status in (Request.Status.FULFILLED, Request.Status.CLOSED, Request.Status.CANCELLED):
        raise DomainError("This request is already finished.")
    if req.requester_id != user.pk and user.role != Role.COMPANY_ADMIN:
        raise DomainError("Only the person who raised the request can cancel it.")
    if RequestLink.objects.filter(request=req).exists():
        raise DomainError("Something was already done for this request. Close it instead.")
    req.status = Request.Status.CANCELLED
    req.save(update_fields=["status", "updated_at"])
    log(req, "cancelled", user)
    return req


def _need_open(req):
    if req.status not in OPEN:
        raise DomainError("Only an approved request can be fulfilled.")


def _refresh(req, user):
    lines = list(RequestLine.objects.filter(request=req))
    if lines and all(l.fulfilled_qty >= l.qty for l in lines):
        req.status = Request.Status.FULFILLED
    elif any(l.fulfilled_qty > 0 for l in lines) or RequestLink.objects.filter(request=req).exists():
        req.status = Request.Status.PARTLY
    req.save(update_fields=["status", "updated_at"])


def _link(req, kind, ref_id, ref_no, note=""):
    RequestLink.objects.create(organization=req.organization, request=req, kind=kind, ref_id=ref_id, ref_no=ref_no, note=note[:250])


@transaction.atomic
def make_po(req, user, supplier, date):
    from apps.procurement import services as ps
    _need_open(req)
    if req.kind not in ("purchase", "asset"):
        raise DomainError("Only a purchase or asset request becomes a purchase order.")
    todo = [l for l in RequestLine.objects.filter(request=req) if l.fulfilled_qty < l.qty]
    if not todo:
        raise DomainError("Everything on this request is already ordered.")
    lines = [{"item": l.item, "description": l.description, "qty": l.qty - l.fulfilled_qty, "unit_price": l.est_price} for l in todo]
    po = ps.create_po(org=req.organization, supplier=supplier, date=date, lines=lines, project=req.project, memo=f"From {req.number}: {req.title}", user=user)
    for l in todo:
        l.fulfilled_qty = l.qty
        l.save(update_fields=["fulfilled_qty"])
    _link(req, "purchase_order", po.pk, po.number)
    log(req, "purchase order", user, po.number)
    _refresh(req, user)
    return po


@transaction.atomic
def issue_from_store(req, user, date, qtys=None):
    """Issue the goods from the store to the department / project (what is available is issued; the rest stays open)."""
    from apps.procurement import services as ps
    from apps.procurement.models import StockLevel
    _need_open(req)
    if req.kind != "material":
        raise DomainError("Only a material request is issued from a store.")
    done, short = [], []
    for l in RequestLine.objects.filter(request=req).select_related("item"):
        left = l.qty - l.fulfilled_qty
        if l.item_id is None or left <= 0:
            continue
        want = min(left, D((qtys or {}).get(str(l.pk), left)))
        lv = StockLevel.objects.filter(item=l.item, warehouse=req.warehouse).first()
        have = lv.qty if lv else Decimal("0")
        give = min(want, have)
        if give <= 0:
            short.append(f"{l.item.name}")
            continue
        ps.issue_stock(l.item, give, date, reason=f"{req.number} {req.title}"[:100], project=req.project, user=user, warehouse=req.warehouse,
                       purpose="construction" if req.project_id else "maintenance")
        l.fulfilled_qty += give
        l.save(update_fields=["fulfilled_qty"])
        done.append(f"{l.item.name} {give}")
    if not done:
        raise DomainError("Nothing could be issued: the store has none of the requested items." + (f" ({', '.join(short)})" if short else ""))
    _link(req, "stock_issue", None, ", ".join(done)[:60], "; ".join(done))
    log(req, "issued", user, "; ".join(done) + (f". Short: {', '.join(short)}" if short else ""))
    _refresh(req, user)
    return {"issued": done, "short": short}


@transaction.atomic
def transfer(req, user, date):
    from apps.procurement import inventory
    _need_open(req)
    if req.kind != "transfer":
        raise DomainError("Only a transfer request moves stock between stores.")
    done = []
    for l in RequestLine.objects.filter(request=req).select_related("item"):
        left = l.qty - l.fulfilled_qty
        if l.item_id is None or left <= 0:
            continue
        inventory.transfer_stock(l.item, left, req.warehouse, req.to_warehouse, date, f"{req.number}", user)
        l.fulfilled_qty = l.qty
        l.save(update_fields=["fulfilled_qty"])
        done.append(f"{l.item.name} {left}")
    if not done:
        raise DomainError("Nothing left to transfer.")
    _link(req, "transfer", None, f"{req.warehouse.code}→{req.to_warehouse.code}", "; ".join(done))
    log(req, "transferred", user, "; ".join(done))
    _refresh(req, user)
    return done


@transaction.atomic
def make_work_order(req, user, property, unit=None, category="other"):
    from apps.maintenance import services as ms
    _need_open(req)
    if req.kind != "service":
        raise DomainError("Only a service request becomes a work order.")
    wo = ms.create_work_order(org=req.organization, property=property, unit=unit or req.unit, title=req.title[:200], description=req.justification, category=category,
                              channel="portal" if req.source == "portal" else "staff", user=user)
    _link(req, "work_order", wo.pk, wo.number)
    for l in RequestLine.objects.filter(request=req):
        l.fulfilled_qty = l.qty
        l.save(update_fields=["fulfilled_qty"])
    req.status = Request.Status.FULFILLED
    req.save(update_fields=["status", "updated_at"])
    log(req, "work order", user, wo.number)
    return wo


@transaction.atomic
def mark_fulfilled(req, user, note, ref=""):
    """For payment, asset, custom and any case handled outside (the person records what was done)."""
    _need_open(req)
    if not (note or "").strip():
        raise DomainError("Write what was done.")
    for l in RequestLine.objects.filter(request=req):
        l.fulfilled_qty = l.qty
        l.save(update_fields=["fulfilled_qty"])
    _link(req, "manual", None, ref[:60], note)
    req.status = Request.Status.FULFILLED
    req.save(update_fields=["status", "updated_at"])
    log(req, "fulfilled", user, note)
    return req


@transaction.atomic
def close(req, user, note=""):
    if req.status not in OPEN + (Request.Status.FULFILLED,):
        raise DomainError("Only an approved or fulfilled request can be closed.")
    req.status = Request.Status.CLOSED
    req.save(update_fields=["status", "updated_at"])
    log(req, "closed", user, note)
    return req


def proposals(org):
    """Items at or below their reorder level, with a suggested quantity (to twice the level)."""
    from apps.procurement.models import StockItem
    out = []
    for it in StockItem.objects.filter(organization=org, is_active=True, reorder_level__gt=0):
        if it.qty_on_hand <= it.reorder_level:
            out.append({"item": it.pk, "code": it.code, "name": it.name, "uom": it.uom, "on_hand": it.qty_on_hand, "reorder_level": it.reorder_level,
                        "suggested": (it.reorder_level * 2 - it.qty_on_hand).quantize(Decimal("0.001")), "avg_cost": round(it.avg_cost, 2) if it.qty_on_hand else 0})
    return out
