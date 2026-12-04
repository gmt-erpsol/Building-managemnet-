"""DEMO data for human resources: departments, employees, pay components, leave, attendance and payroll runs for the past months.
Created through the real services, so the figures (tax, pension, accounting entries) are the ones the program really calculates."""
import calendar
from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand

from apps.core.exceptions import DomainError
from apps.core.models import Organization, Role, User
from apps.hr import services as hr
from apps.hr.models import AttendanceRecord, Department, Employee, EmployeeComponent, PayComponent, PayrollRun

PW = "DemoPass-12345"
DEPTS = ["Management", "Finance", "Property & Leasing", "Maintenance", "Hotel", "Security & Cleaning"]
# (name, gender, job, department index, type, basic, taxable allowance, non-taxable allowance, years employed)
PEOPLE = [
    ("Abebe Kebede", "M", "General manager", 0, "permanent", 45000, 6000, 3000, 6), ("Selam Tesfaye", "F", "Finance manager", 1, "permanent", 32000, 3000, 1500, 5),
    ("Hana Girma", "F", "Accountant", 1, "permanent", 18000, 1500, 1000, 3), ("Dawit Alemu", "M", "Leasing officer", 2, "permanent", 15000, 1000, 1000, 2),
    ("Marta Bekele", "F", "Property manager", 2, "permanent", 26000, 2500, 1500, 4), ("Yonas Haile", "M", "Maintenance supervisor", 3, "permanent", 14000, 800, 800, 4),
    ("Bereket Tadesse", "M", "Electrician", 3, "permanent", 9500, 0, 800, 2), ("Tigist Worku", "F", "Plumber", 3, "contract", 8500, 0, 600, 1),
    ("Rahel Mulugeta", "F", "Hotel receptionist", 4, "permanent", 8000, 0, 700, 2), ("Samuel Desta", "M", "Housekeeping supervisor", 4, "permanent", 9000, 0, 700, 3),
    ("Almaz Getachew", "F", "Cleaner", 5, "permanent", 4500, 0, 500, 2), ("Kidus Ayele", "M", "Security guard", 5, "casual", 4200, 0, 400, 1),
]
COMPONENTS = [   # name, kind, calc, taxable, pension, default
    ("Transport allowance", "earning", "fixed", False, False, "600"), ("Responsibility allowance", "earning", "percent_basic", True, True, "5"),
    ("Staff loan repayment", "deduction", "fixed", False, False, "0"), ("Staff union dues", "deduction", "fixed", True, False, "50")]


class Command(BaseCommand):
    help = "DEMO human-resources data (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--org", help="slug or name of the demo company (default: every company that is flagged as demo)")
        parser.add_argument("--force", action="store_true", help="also fill a company that is not flagged as demo")

    def handle(self, *a, **o):
        if o.get("org") and not hasattr(o["org"], "pk"):           # command line: a slug or a name
            key = str(o["org"])
            found = Organization.objects.filter(slug__iexact=key) or Organization.objects.filter(name__iexact=key)
            if not found:
                self.stdout.write(self.style.ERROR(f"No company called '{key}'. Companies: " + ", ".join(f"{x.slug} ({x.name})" for x in Organization.objects.all())))
                return
            if not found[0].is_demo and not o.get("force"):
                self.stdout.write(self.style.ERROR(f"'{found[0].name}' is not a demo company. Add --force if you really want sample HR records in it."))
                return
            orgs = [found[0]]
        elif o.get("org"):
            orgs = [o["org"]]                                        # called from the demo generator
        else:
            orgs = list(Organization.objects.filter(is_demo=True)) or list(Organization.objects.filter(slug="demo"))
        for org in orgs:
            self.fill(org, o.get("actor"))

    def fill(self, org, actor=None):
        # the demo people carry a recognisable pension number; employees somebody saved themselves do not stop the demo data
        if Employee.objects.filter(organization=org, pension_no__startswith="PN-70", national_id__startswith="ID100").exists():
            self.stdout.write(f"{org.name}: already has the demo HR records, nothing to do.")
            return
        un = (lambda n: n) if org.slug == "demo" else (lambda n: f"{n}.{org.slug}")
        today = date.today()
        admin = actor or User.objects.filter(organization=org, role=Role.COMPANY_ADMIN).order_by("id").first()
        if not User.objects.filter(username=un("hr")).exists():
            User.objects.create_user(un("hr"), password=PW, organization=org, role=Role.HR_MANAGER)
        deps = [Department.objects.get_or_create(organization=org, name=n)[0] for n in DEPTS]
        comps = [PayComponent.objects.get_or_create(organization=org, name=n, defaults=dict(kind=k, calc=c, taxable=t, pension_applies=p, default_amount=Decimal(d)))[0]
                 for n, k, c, t, p, d in COMPONENTS]
        emps = []
        for i, (name, g, job, d, kind, basic, tax_all, free_all, yrs) in enumerate(PEOPLE, 1):
            hire = date(today.year - yrs, 1 + (i * 3) % 12, 1)
            e = Employee.objects.create(organization=org, employee_no=hr.next_employee_no(org), full_name=name, gender=g, job_title=job, department=deps[d], employment_type=kind,
                                        hire_date=hire, basic_salary=Decimal(basic), allowance_taxable=Decimal(tax_all), allowance_nontaxable=Decimal(free_all),
                                        phone=f"09115{i:05d}", email=f"{name.split()[0].lower()}@example.com", national_id=f"ID{100200 + i}", tin=f"00{400100 + i}",
                                        pension_no=f"PN-{7000 + i}", bank_name="Commercial Bank of Ethiopia", bank_account=f"1000{200000 + i * 13}",
                                        emergency_name="Family contact", emergency_phone=f"09116{i:05d}", annual_leave_days=16 + min(yrs, 6))
            emps.append(e)
            hr.give_defaults_to_employee(e)
        for c in comps:                                    # a few people have a loan repayment; the manager gets a larger responsibility percent
            if c.name == "Staff loan repayment":
                for e in (emps[5], emps[9]):
                    EmployeeComponent.objects.update_or_create(employee=e, component=c, defaults={"organization": org, "amount": Decimal("500")})
            if c.name == "Responsibility allowance":
                for e in (emps[0], emps[1], emps[4]):
                    EmployeeComponent.objects.update_or_create(employee=e, component=c, defaults={"organization": org, "amount": Decimal("10")})
                for e in (emps[10], emps[11], emps[6], emps[7]):
                    EmployeeComponent.objects.filter(employee=e, component=c).delete()
        # leave: some approved, one pending, one rejected
        try:
            mon = today - timedelta(days=today.weekday())
            for e, off, days, st in [(emps[3], -40, 5, "approve"), (emps[6], -20, 3, "approve"), (emps[8], 7, 4, "pending"), (emps[2], 21, 6, "pending"), (emps[9], -10, 2, "reject")]:
                start = mon + timedelta(days=off)
                lr = hr.request_leave(org, e, "annual", start, start + timedelta(days=days - 1), days, "Demo leave", admin)
                if st != "pending":
                    hr.decide_leave(lr, st == "approve", admin)
            lr = hr.request_leave(org, emps[7], "sick", mon - timedelta(days=30), mon - timedelta(days=28), 3, "Demo sick leave", admin)
            hr.decide_leave(lr, True, admin)
        except DomainError:
            pass
        # attendance for the last 14 days (weekdays): mostly present, a few late / absent
        for back in range(1, 15):
            d = today - timedelta(days=back)
            if d.weekday() >= 5:
                continue
            for j, e in enumerate(emps):
                if e.hire_date > d:
                    continue
                st = "absent" if (back + j) % 17 == 0 else "late" if (back + j) % 9 == 0 else "present"
                AttendanceRecord.objects.update_or_create(employee=e, date=d, defaults={"organization": org, "status": st, "note": ""})
        # payroll: the last two complete months are approved and paid and their tax and pension remitted; the month before is also done
        months = []
        y, m = today.year, today.month
        for _ in range(3):
            m -= 1
            if m == 0:
                y, m = y - 1, 12
            months.append((y, m))
        for y, m in reversed(months):
            try:
                run = hr.create_run(org, y, m, admin)
                hr.approve_run(run, admin)
                last = date(y, m, calendar.monthrange(y, m)[1])
                hr.pay_run(run, "bank_transfer", min(last + timedelta(days=2), today), admin)
                hr.remit_run(run, "bank_transfer", min(last + timedelta(days=9), today), admin)
            except DomainError as err:
                self.stdout.write(f"Demo payroll {y}-{m:02d} skipped: {err}")
        # the current month is left as a draft so the screen shows a payroll that can still be adjusted
        try:
            if not PayrollRun.objects.filter(organization=org, year=today.year, month=today.month).exists():
                hr.create_run(org, today.year, today.month, admin)
        except DomainError:
            pass
        self.stdout.write(self.style.SUCCESS("Demo HR data created: departments, employees, pay components, leave, attendance and payroll. Login: hr / DemoPass-12345"))
