"""Approval workflows: 'an action of this kind above this amount must be approved by this role first'.
The action's view calls gate(); if approval is needed it answers 409 with the request number and nothing is changed.
After the approver approves, the same person repeats the action once and it goes through (the approval is then used up)."""
from decimal import Decimal

from django.utils import timezone
from rest_framework.response import Response

from .exceptions import DomainError
from .models import ApprovalPolicy, ApprovalRequest, CustomRole, Role, User, record_audit

EVENTS = {
    "po.approve": ("Approve a purchase order", "procurement"),
    "supplier.bill": ("Enter a supplier bill", "procurement"),
    "hotel.discount": ("Give a hotel discount", "hotel"),
    "general.payment": ("Pay out money / record an expense (cash entries)", "accounting"),
}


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
                                              summary=(summary or EVENTS.get(event, (event,))[0])[:300], approver_role=pol.approver_role, requested_by=user)
        record_audit(user, "approval.request", pend, event=event, amount=str(amount))
    return Response({"detail": f"Approval needed: this needs approval from {who}. Request #{pend.id} is waiting. Ask them to approve it under System Administration → Approvals, then repeat this action.",
                     "approval_request": pend.id, "approval_needed": True}, status=409)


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
