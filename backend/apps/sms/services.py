import re
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.billing.models import Invoice
from apps.core.exceptions import DomainError
from apps.core.models import record_audit

from .models import SmsMessage
from .providers import get_provider

PHONE = re.compile(r"^\+?\d{9,15}$")


def clean_phone(raw: str) -> str:
    p = re.sub(r"[\s\-()]", "", raw or "")
    if not PHONE.match(p):
        raise DomainError(f"'{raw}' is not a valid phone number (use digits, optionally starting with +).")
    return p


def send_sms(org, to, body, user=None, kind="manual", related_id="", dedupe_key="") -> SmsMessage | None:
    """Queue then send through the configured provider. A dedupe_key makes the call idempotent (returns None if already sent)."""
    to = clean_phone(to)
    body = (body or "").strip()
    if not body:
        raise DomainError("Message text is required.")
    if len(body) > 480:
        raise DomainError("Message is too long (480 characters maximum).")
    provider = get_provider()
    try:
        with transaction.atomic():
            m = SmsMessage.objects.create(organization=org, to=to, body=body, provider=provider.name, kind=kind, related_id=str(related_id),
                                          dedupe_key=dedupe_key, created_by=user if getattr(user, "pk", None) else None)
    except IntegrityError:
        return None
    try:
        m.provider_ref = provider.send(to, body)
        m.status, m.sent_at = SmsMessage.Status.SENT, timezone.now()
    except Exception as e:  # provider failures are recorded, never lost
        m.status, m.error = SmsMessage.Status.FAILED, str(e)[:300]
    m.save()
    record_audit(user, "sms.send", m, to=to, status=m.status)
    return m


def send_rent_reminders(org, as_of, days_before=3, user=None) -> dict:
    """Upcoming (due within N days) and overdue open invoices. Upcoming: once per invoice. Overdue: once per week per invoice."""
    sent = skipped_no_phone = 0
    iso_week = as_of.isocalendar()
    qs = Invoice.objects.filter(organization=org, kind="invoice", status="open", due_date__lte=as_of + timedelta(days=days_before)).select_related("tenant")
    for i in qs:
        t = i.tenant
        if not t.phone:
            skipped_no_phone += 1
            continue
        overdue = i.due_date < as_of
        key = f"overdue-{i.id}-{iso_week[0]}-{iso_week[1]}" if overdue else f"upcoming-{i.id}"
        text = (f"Reminder: invoice {i.number} balance {i.balance:,.2f} was due {i.due_date}. Please pay to avoid penalties."
                if overdue else f"Reminder: invoice {i.number} balance {i.balance:,.2f} is due on {i.due_date}.")
        try:
            m = send_sms(org, t.phone, text, user, kind="overdue" if overdue else "upcoming", related_id=i.id, dedupe_key=key)
        except DomainError:
            skipped_no_phone += 1
            continue
        if m is not None:
            sent += 1
    return {"sent": sent, "skipped_no_valid_phone": skipped_no_phone}
