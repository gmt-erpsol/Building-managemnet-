from django.core.management.base import BaseCommand
from django.db import IntegrityError, transaction

from apps.core.models import Role, User


class Command(BaseCommand):
    help = ("Remove the old demo login 'admin' / DemoPass-12345 from demo companies. Deleted when nothing refers to it, otherwise "
            "kept as an inactive record without a password (entries it made stay attributed to it). Only touches demo companies.")

    def handle(self, *a, **o):
        n = 0
        for u in User.objects.filter(username="admin", organization__is_demo=True, role=Role.COMPANY_ADMIN):
            if not u.check_password("DemoPass-12345"):
                continue                      # somebody changed it on purpose: leave it alone
            try:
                with transaction.atomic():
                    u.delete()
                self.stdout.write("Deleted demo login 'admin'.")
            except Exception:                 # protected references (journals, approvals, ...): keep the record, remove the login
                u.refresh_from_db()
                u.set_unusable_password(); u.is_active = False; u.save()
                self.stdout.write("Demo login 'admin' disabled (it has records attached, so it cannot be deleted).")
            n += 1
        if not n:
            self.stdout.write("No old demo login to remove.")
