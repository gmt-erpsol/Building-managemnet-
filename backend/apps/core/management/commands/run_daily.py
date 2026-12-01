from django.core.management.base import BaseCommand

from apps.core.tasks import run_daily_for_all


class Command(BaseCommand):
    help = "Run daily jobs (lease expiry + billing run). Idempotent; schedule with cron or Celery beat."

    def handle(self, *a, **o):
        self.stdout.write(str(run_daily_for_all()))
