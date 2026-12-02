from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounting.seed import create_fiscal_year, seed_default_chart
from apps.core.models import MODULE_KEYS, ModuleEntitlement, Organization, Role, User


class Command(BaseCommand):
    help = "Create a customer organization with admin user, licensed modules, chart of accounts and fiscal year."

    def add_arguments(self, p):
        p.add_argument("--name", required=True)
        p.add_argument("--slug", required=True)
        p.add_argument("--admin", required=True, help="admin username")
        p.add_argument("--password", required=True)
        p.add_argument("--modules", default=",".join(MODULE_KEYS), help="comma separated")
        p.add_argument("--fy-start", default=f"{date.today().year}-01-01")

    @transaction.atomic
    def handle(self, *a, **o):
        org = Organization.objects.create(name=o["name"], slug=o["slug"])
        mods = [m for m in o["modules"].split(",") if m]
        for m in MODULE_KEYS:
            ModuleEntitlement.objects.create(organization=org, module=m, enabled=m in mods)
        first = not User.objects.filter(can_manage_companies=True).exists()      # the first company created is the head office
        User.objects.create_user(o["admin"], password=o["password"], organization=org, role=Role.COMPANY_ADMIN, can_manage_companies=first)
        seed_default_chart(org)
        y, m, d = map(int, o["fy_start"].split("-"))
        create_fiscal_year(org, date(y, m, d), f"FY{y}")
        self.stdout.write(self.style.SUCCESS(f"Organization '{org.name}' created."))
