from django.core.management.base import BaseCommand

from apps.core.platform import OWNER_DEFAULT_PASSWORD, OWNER_USERNAME, ensure_platform_owner


class Command(BaseCommand):
    help = f"Create the platform owner login ({OWNER_USERNAME}) if it is missing. --reset-password puts the default password back (recovery)."

    def add_arguments(self, p):
        p.add_argument("--reset-password", action="store_true")

    def handle(self, *a, **o):
        u, state = ensure_platform_owner(reset_password=o["reset_password"])
        if state == "conflict":
            self.stderr.write(f"A company user is already called '{u.username}'. Rename that user first, then run this again.")
            return
        msg = {"created": "created", "exists": "already exists (password unchanged)", "reset": "password reset", "reactivated": "re-activated"}[state]
        self.stdout.write(self.style.SUCCESS(f"Platform owner '{u.username}' {msg}." + (f" Default password: {OWNER_DEFAULT_PASSWORD}" if state in ("created", "reset") else "")))
