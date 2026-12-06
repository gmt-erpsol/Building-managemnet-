"""Approval workflows: 'an action of this kind above this amount must be approved by this role first'.
The action's view calls gate(); if approval is needed it answers 409 with the request number and nothing is changed.
After the approver approves, the same person repeats the action once and it goes through (the approval is then used up)."""
from decimal import Decimal

from django.utils import timezone
from rest_framework.response import Response

from .exceptions import DomainError
from .models import ApprovalPolicy, ApprovalRequest, CustomRole, Role, User, record_audit

EVENTS = {
    # --- checked automatically by the screens named in the comment
    "po.approve": ("Approve a purchase order", "procurement"),
    "supplier.bill": ("Enter a supplier bill", "procurement"),
    "supplier.payment": ("Pay a supplier bill", "procurement"),
    "hotel.discount": ("Give a hotel discount", "hotel"),
    "general.payment": ("Pay out money / record an expense (cash entries)", "accounting"),
    "journal.reverse": ("Reverse a posted journal entry", "accounting"),
    "invoice.void": ("Void a tenant invoice", "billing"),
    "invoice.credit_note": ("Issue a credit note to a tenant", "billing"),
    "penalty.waive": ("Waive a late-payment penalty", "billing"),
    "deposit.settle": ("Refund or settle a tenant's security deposit", "leasing"),
    "lease.terminate": ("End a lease", "leasing"),
    "payroll.approve": ("Approve a monthly payroll", "hr"),
    "payroll.pay": ("Pay out a monthly payroll", "hr"),
    "asset.dispose": ("Dispose of or sell a fixed asset", "assets"),
}
# Cases that people open by hand (Approvals -> New request) because no screen can check them automatically. They are offered to every company.
MANUAL_EVENTS = {
    # decided on the Requests screen itself (a workflow here sets who approves a request of that type, and from what amount)
    "request.purchase": ("Purchase request", "requests"),
    "request.material": ("Material or store request", "requests"),
    "request.transfer": ("Stock transfer request", "requests"),
    "request.payment": ("Payment request", "requests"),
    "request.service": ("Service or maintenance request", "requests"),
    "request.asset": ("Asset request", "requests"),
    "request.custom": ("Other request", "requests"),
    "manual.rent_discount": ("Rent discount or free period for a tenant", "leasing"),
    "manual.lease_exception": ("Lease exception (special terms, late start, early move-in)", "leasing"),
    "manual.refund": ("Refund to a customer or guest", "billing"),
    "manual.write_off": ("Write off a bad debt", "billing"),
    "manual.price_change": ("Change a price, rate or tariff", "billing"),
    "manual.hotel_complimentary": ("Complimentary room or free service for a guest", "hotel"),
    "manual.hotel_late_checkout": ("Late check-out or early check-in without charge", "hotel"),
    "manual.hotel_rate_override": ("Room rate below the standard rate", "hotel"),
    "manual.purchase_request": ("Purchase request / requisition", "procurement"),
    "manual.new_supplier": ("Add or change a supplier's bank details", "procurement"),
    "manual.contract_signing": ("Sign a contract or agreement", "procurement"),
    "manual.stock_writeoff": ("Write off damaged or lost stock", "procurement"),
    "manual.advance_payment": ("Advance payment to a supplier or contractor", "procurement"),
    "manual.petty_cash": ("Petty cash top-up", "accounting"),
    "manual.budget_change": ("Budget increase or transfer between budgets", "accounting"),
    "manual.period_reopen": ("Re-open a closed accounting period", "accounting"),
    "manual.hire": ("Hire a new employee", "hr"),
    "manual.salary_change": ("Salary change or promotion", "hr"),
    "manual.leave_exception": ("Leave beyond the allowance / unpaid leave", "hr"),
    "manual.overtime": ("Overtime payment", "hr"),
    "manual.termination": ("Employee termination / final settlement", "hr"),
    "manual.maintenance_cost": ("Maintenance or repair work above the usual cost", "maintenance"),
    "manual.project_variation": ("Construction variation order / extra cost", "construction"),
    "manual.asset_purchase": ("Buy a fixed asset", "assets"),
    "manual.access_request": ("Give a user special access or permission", "system"),
    "manual.data_correction": ("Correct or delete a posted record", "system"),
}


def all_events(org):
    """Built-in cases + the manual cases every company gets + the company's own added cases: {code: (label, module)}."""
    out = {**EVENTS, **MANUAL_EVENTS}
    if org is not None:
        from .models import ApprovalCase
        for c in ApprovalCase.objects.filter(organization=org, is_active=True):
            out[c.code] = (c.name, c.module or "custom")
    return out


def event_label(org, code):
    if code in EVENTS:
        return EVENTS[code][0]
    if code in MANUAL_EVENTS:
        return MANUAL_EVENTS[code][0]
    from .models import ApprovalCase
    c = ApprovalCase.objects.filter(organization=org, code=code).first()
    return c.name if c else code


def is_manual(code):
    """True for cases that no screen checks by itself (manual and custom): the person opens a request."""
    return code not in EVENTS


def role_key(user):
    return user.custom_role.code if user.custom_role_id else user.role


def role_label(org, code):
    cr = CustomRole.objects.filter(organization=org, code=code).first()
    if cr:
        return cr.name
    return Role(code).label if code in Role.values else code


def is_approver(user, approver_role):
    return user.role == Role.COMPANY_ADMIN or role_key(user) == approver_role


def valid_role_code(org, code):
    return code in Role.values or CustomRole.objects.filter(organization=org, code=code, is_active=True).exists()


def policy_for(org, event, amount):
    amount = Decimal(str(amount or 0))
    return (ApprovalPolicy.objects.filter(organization=org, event=event, is_active=True, min_amount__lte=amount)
            .order_by("-min_amount", "-id").first())


def gate(request, event, subject, amount, summary=""):
    """Return None when the action may go ahead, or a 409 Response explaining that approval is needed."""
    user = request.user
    org = user.organization
    if org is None or user.is_superuser:
        return None
    amount = Decimal(str(amount or 0)).quantize(Decimal("0.01"))
    pol = policy_for(org, event, amount)
    if pol is None or is_approver(user, pol.approver_role):
        return None
    used = ApprovalRequest.objects.filter(organization=org, event=event, subject=subject, amount=amount, requested_by=user,
                                          status=ApprovalRequest.Status.APPROVED).order_by("id").first()
    if used:
        used.status = ApprovalRequest.Status.USED
        used.save(update_fields=["status"])
        record_audit(user, "approval.used", used, event=event, subject=subject)
        return None
    who = role_label(org, pol.approver_role)
    pend = ApprovalRequest.objects.filter(organization=org, event=event, subject=subject, amount=amount, requested_by=user,
                                          status=ApprovalRequest.Status.PENDING).first()
    if pend is None:
        pend = ApprovalRequest.objects.create(organization=org, policy=pol, event=event, subject=subject, amount=amount,
                                              summary=(summary or event_label(org, event))[:300], approver_role=pol.approver_role, requested_by=user)
        record_audit(user, "approval.request", pend, event=event, amount=str(amount))
    return Response({"detail": f"Approval needed: this needs approval from {who}. Request #{pend.id} is waiting. Ask them to approve it under System Administration → Approvals, then repeat this action.",
                     "approval_request": pend.id, "approval_needed": True}, status=409)


def open_request(user, event, amount, summary):
    """A person asks for approval of a case no screen checks by itself (manual or the company's own). It follows the same workflow rule (who approves, from what amount)."""
    org = user.organization
    if org is None:
        raise DomainError("Requests belong to a company.")
    if event not in all_events(org) or event in EVENTS:
        raise DomainError("Choose a case from the list.")
    amount = Decimal(str(amount or 0)).quantize(Decimal("0.01"))
    if amount < 0:
        raise DomainError("The amount cannot be negative.")
    pol = policy_for(org, event, amount)
    if pol is None:
        raise DomainError("Nobody has been set to approve this case yet. Ask the company administrator to add a workflow for it (System Administration → Workflows).")
    if not (summary or "").strip():
        raise DomainError("Describe what you are asking approval for.")
    req = ApprovalRequest.objects.create(organization=org, policy=pol, event=event, subject=f"manual:{timezone.now():%Y%m%d%H%M%S%f}", amount=amount,
                                         summary=summary.strip()[:300], approver_role=pol.approver_role, requested_by=user)
    record_audit(user, "approval.request", req, event=event, amount=str(amount))
    return req


def decide(req: ApprovalRequest, user: User, approve: bool, note=""):
    if req.status != ApprovalRequest.Status.PENDING:
        raise DomainError("This request has already been decided.")
    if not is_approver(user, req.approver_role):
        raise DomainError(f"Only {role_label(req.organization, req.approver_role)} can decide this request.")
    if req.requested_by_id == user.pk and user.role != Role.COMPANY_ADMIN:
        raise DomainError("You cannot approve your own request.")
    req.status = ApprovalRequest.Status.APPROVED if approve else ApprovalRequest.Status.REJECTED
    req.decided_by, req.decided_at, req.note = user, timezone.now(), (note or "")[:300]
    req.save()
    record_audit(user, "approval.approved" if approve else "approval.rejected", req, event=req.event, amount=str(req.amount))
    return req
