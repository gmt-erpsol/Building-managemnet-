from datetime import date

from celery import shared_task


def run_daily_for_all(as_of: date | None = None):
    """Daily jobs, safe to run any number of times: expire leases, run billing, assess late penalties (only if a policy exists),
    create due preventive-maintenance work orders, and (only if SMS_AUTO_REMINDERS=1) send rent reminders."""
    from apps.billing.services import generate_invoices
    from apps.billing.services import assess_penalties
    from apps.core.models import Organization
    from apps.leasing.services import expire_leases
    from apps.maintenance.services import generate_preventive
    import os
    as_of = as_of or date.today()
    out = {}
    for org in Organization.objects.filter(is_active=True):
        expired = expire_leases(org, as_of)
        created = generate_invoices(org, as_of)
        pen = assess_penalties(org, as_of)  # no policy -> nothing happens
        prev = generate_preventive(org, as_of)
        row = {"expired_leases": expired, "invoices": len(created), "penalties": pen.get("penalties", 0), "preventive_orders": len(prev)}
        if os.environ.get("SMS_AUTO_REMINDERS") == "1":
            from apps.sms.services import send_rent_reminders
            row["sms"] = send_rent_reminders(org, as_of)
        out[org.slug] = row
    return out


@shared_task
def daily_jobs():
    return run_daily_for_all()
