"""Human resources: employee numbering, leave, and monthly payroll with income tax and pension, posted through the accounting rules engine."""
import calendar
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone

from apps.accounting import rules
from apps.core.exceptions import DomainError
from apps.core.models import Organization, record_audit
from apps.core.settings_store import get_setting

from .models import Employee, LeaveRequest, PayrollLine, PayrollRun, TaxBracket

D = Decimal
ZERO = D("0.00")
q2 = lambda x: D(x).quantize(D("0.01"), rounding=ROUND_HALF_UP)

# Starting table (monthly, Ethiopian employment income tax). It is data, not code: finance can edit it under HR -> Payroll settings
# and MUST confirm it with the tax authority / an accountant before a real payroll is run.
DEFAULT_BRACKETS = [("0", "0", "0"), ("600", "10", "60"), ("1650", "15", "142.50"), ("3200", "20", "302.50"),
                    ("5250", "25", "565"), ("7800", "30", "955"), ("10900", "35", "1500")]


def ensure_brackets(org):
    if not TaxBracket.objects.filter(organization=org).exists():
        TaxBracket.objects.bulk_create([TaxBracket(organization=org, lower=D(a), rate=D(b), deduction=D(c)) for a, b, c in DEFAULT_BRACKETS])
    return list(TaxBracket.objects.filter(organization=org).order_by("lower"))


def tax_for(org, taxable) -> Decimal:
    taxable = D(taxable)
    chosen = None
    for b in ensure_brackets(org):
        if taxable >= b.lower:
            chosen = b
    if chosen is None:
        return ZERO
    return max(ZERO, q2(taxable * chosen.rate / 100 - chosen.deduction))


def next_employee_no(org):
    Organization.objects.select_for_update().get(pk=org.pk)
    nums = [int(e[4:]) for e in Employee.objects.filter(organization=org, employee_no__startswith="EMP-").values_list("employee_no", flat=True) if e[4:].isdigit()]
    return f"EMP-{(max(nums) if nums else 0) + 1:04d}"


def calc(org, emp, overtime=0, other_deduction=0) -> dict:
    """Pay figures for one employee for one month."""
    ee_pct, er_pct = D(get_setting(org, "hr.pension_employee_percent")), D(get_setting(org, "hr.pension_employer_percent"))
    basic, tax_all, free_all = D(emp.basic_salary), D(emp.allowance_taxable), D(emp.allowance_nontaxable)
    overtime, other_deduction = q2(overtime or 0), q2(other_deduction or 0)
    if overtime < 0 or other_deduction < 0:
        raise DomainError("Overtime and other deductions cannot be negative.")
    gross = basic + tax_all + free_all + overtime
    ee = q2(basic * ee_pct / 100) if emp.pension_applies else ZERO
    er = q2(basic * er_pct / 100) if emp.pension_applies else ZERO
    taxable = basic + tax_all + overtime
    if get_setting(org, "hr.pension_reduces_taxable"):
        taxable -= ee
    tax = tax_for(org, taxable)
    net = gross - tax - ee - other_deduction
    if net < 0:
        raise DomainError(f"{emp.full_name}: deductions are larger than the pay.")
    return dict(basic=q2(basic), allowance_taxable=q2(tax_all), allowance_nontaxable=q2(free_all), overtime=overtime, other_deduction=other_deduction,
                gross=q2(gross), taxable_income=q2(taxable), income_tax=tax, employee_pension=ee, employer_pension=er, net_pay=q2(net))


def _totals(run):
    ls = list(run.lines.all())
    run.gross = sum((l.gross for l in ls), ZERO)
    run.income_tax = sum((l.income_tax for l in ls), ZERO)
    run.employee_pension = sum((l.employee_pension for l in ls), ZERO)
    run.employer_pension = sum((l.employer_pension for l in ls), ZERO)
    run.other_deductions = sum((l.other_deduction for l in ls), ZERO)
    run.net_pay = sum((l.net_pay for l in ls), ZERO)
    run.save(update_fields=["gross", "income_tax", "employee_pension", "employer_pension", "other_deductions", "net_pay"])


@transaction.atomic
def create_run(org, year, month, user):
    year, month = int(year), int(month)
    if not (1 <= month <= 12 and 2000 <= year <= 2100):
        raise DomainError("Choose a valid month and year.")
    if PayrollRun.objects.filter(organization=org, year=year, month=month).exists():
        raise DomainError("A payroll for this month already exists. Open it from the list.")
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    emps = Employee.objects.filter(organization=org, hire_date__lte=last).exclude(status="terminated").order_by("employee_no")
    emps = [e for e in emps if e.end_date is None or e.end_date >= first]
    if not emps:
        raise DomainError("There are no active employees to pay for this month.")
    run = PayrollRun.objects.create(organization=org, number=f"PAY-{year}-{month:02d}", year=year, month=month, created_by=user)
    for e in emps:
        PayrollLine.objects.create(organization=org, run=run, employee=e, employee_no=e.employee_no, employee_name=e.full_name, **calc(org, e))
    _totals(run)
    record_audit(user, "payroll.create", run, month=f"{year}-{month:02d}", employees=len(emps))
    return run


@transaction.atomic
def update_line(line, overtime, other_deduction, user):
    run = PayrollRun.objects.select_for_update().get(pk=line.run_id)
    if run.status != "draft":
        raise DomainError("Only a draft payroll can be changed.")
    for k, v in calc(run.organization, line.employee, overtime, other_deduction).items():
        setattr(line, k, v)
    line.save()
    _totals(run)
    return line


@transaction.atomic
def delete_run(run, user):
    if run.status != "draft":
        raise DomainError("Only a draft payroll can be deleted.")
    record_audit(user, "payroll.delete", run, month=f"{run.year}-{run.month:02d}")
    run.delete()


def _last_day(run):
    return date(run.year, run.month, calendar.monthrange(run.year, run.month)[1])


@transaction.atomic
def approve_run(run, user):
    run = PayrollRun.objects.select_for_update().get(pk=run.pk)
    if run.status != "draft":
        raise DomainError("This payroll is already approved.")
    if not run.lines.exists():
        raise DomainError("The payroll has no employees.")
    gross_pay = run.gross
    je = rules.post_event(run.organization, "payroll.approve", _last_day(run),
                          [{"role": "salary", "amount": gross_pay}, {"role": "employer_pension", "amount": run.employer_pension},
                           {"role": "paye", "amount": run.income_tax}, {"role": "pension", "amount": run.employee_pension + run.employer_pension},
                           {"role": "deductions", "amount": run.other_deductions}, {"role": "net", "amount": run.net_pay}],
                          memo=f"Payroll {run.number}", user=user, source_type="payroll", source_id=run.number, idempotency_key=f"payroll-approve-{run.pk}")
    run.status, run.approve_journal, run.approved_at = "approved", je, timezone.now()
    run.save(update_fields=["status", "approve_journal", "approved_at"])
    record_audit(user, "payroll.approve", run, net=str(run.net_pay))
    return run


@transaction.atomic
def pay_run(run, method, on, user):
    run = PayrollRun.objects.select_for_update().get(pk=run.pk)
    if run.status != "approved":
        raise DomainError("Approve the payroll before paying it." if run.status == "draft" else "This payroll is already paid.")
    je = rules.post_event(run.organization, "payroll.pay", on,
                          [{"role": "payable", "amount": run.net_pay}, {"role": "settlement", "amount": run.net_pay, "account": rules.method_account(run.organization, method)}],
                          memo=f"Salaries {run.number}", user=user, source_type="payroll_pay", source_id=run.number, idempotency_key=f"payroll-pay-{run.pk}")
    run.status, run.pay_journal, run.paid_at = "paid", je, timezone.now()
    run.save(update_fields=["status", "pay_journal", "paid_at"])
    record_audit(user, "payroll.pay", run, net=str(run.net_pay), method=method)
    return run


@transaction.atomic
def remit_run(run, method, on, user):
    run = PayrollRun.objects.select_for_update().get(pk=run.pk)
    if run.status == "draft":
        raise DomainError("Approve the payroll first.")
    if run.remit_journal_id:
        raise DomainError("Income tax and pension for this payroll were already paid to the authorities.")
    pension = run.employee_pension + run.employer_pension
    total = run.income_tax + pension
    je = rules.post_event(run.organization, "payroll.remit", on,
                          [{"role": "paye", "amount": run.income_tax}, {"role": "pension", "amount": pension},
                           {"role": "settlement", "amount": total, "account": rules.method_account(run.organization, method)}],
                          memo=f"Tax and pension {run.number}", user=user, source_type="payroll_remit", source_id=run.number, idempotency_key=f"payroll-remit-{run.pk}")
    run.remit_journal, run.remitted_at = je, timezone.now()
    run.save(update_fields=["remit_journal", "remitted_at"])
    record_audit(user, "payroll.remit", run, total=str(total), method=method)
    return run


# ---- leave ---------------------------------------------------------------------------------------------

def leave_balance(emp, year=None):
    year = year or date.today().year
    taken = sum((l.days for l in LeaveRequest.objects.filter(employee=emp, kind="annual", status="approved", start_date__year=year)), D("0"))
    pending = sum((l.days for l in LeaveRequest.objects.filter(employee=emp, kind="annual", status="pending", start_date__year=year)), D("0"))
    return {"year": year, "entitlement": emp.annual_leave_days, "taken": taken, "pending": pending, "remaining": D(emp.annual_leave_days) - taken}


@transaction.atomic
def request_leave(org, emp, kind, start, end, days, reason, user):
    if end < start:
        raise DomainError("The end date is before the start date.")
    days = D(days) if days not in (None, "") else D((end - start).days + 1)
    if days <= 0 or days > (end - start).days + 1:
        raise DomainError("Days must be more than zero and fit inside the dates.")
    if LeaveRequest.objects.filter(employee=emp, status__in=["pending", "approved"], start_date__lte=end, end_date__gte=start).exists():
        raise DomainError("This employee already has leave in those dates.")
    if kind == "annual" and days > leave_balance(emp, start.year)["remaining"]:
        raise DomainError("This is more than the employee's remaining annual leave.")
    lr = LeaveRequest.objects.create(organization=org, employee=emp, kind=kind, start_date=start, end_date=end, days=days, reason=reason or "")
    record_audit(user, "leave.request", lr, employee=emp.employee_no, days=str(days))
    return lr


@transaction.atomic
def decide_leave(lr, approve, user):
    lr = LeaveRequest.objects.select_for_update().get(pk=lr.pk)
    if lr.status != "pending":
        raise DomainError("Only a pending request can be decided.")
    if approve and lr.kind == "annual" and lr.days > leave_balance(lr.employee, lr.start_date.year)["remaining"]:
        raise DomainError("This is more than the employee's remaining annual leave.")
    lr.status, lr.decided_by, lr.decided_at = ("approved" if approve else "rejected"), user, timezone.now()
    lr.save(update_fields=["status", "decided_by", "decided_at"])
    record_audit(user, "leave.approve" if approve else "leave.reject", lr, employee=lr.employee.employee_no)
    return lr
