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

from .models import Employee, HrUnit, EmployeeComponent, LeaveRequest, PayrollLine, PayrollRun, TaxBracket

D = Decimal
ZERO = D("0.00")
q2 = lambda x: D(x).quantize(D("0.01"), rounding=ROUND_HALF_UP)

# Starting tables (monthly, Ethiopian employment income tax). They are data, not code: finance can edit them under HR -> Payroll settings
# and MUST confirm them with the tax authority / an accountant before a real payroll is run.
# LEGACY_BRACKETS is the 2016 schedule (kept so payroll months before the change keep their old result); DEFAULT_BRACKETS is the schedule of
# Proclamation 1395/2025 (0 / 15 / 20 / 25 / 30 / 35 % with deductions 0 / 300 / 500 / 850 / 1,350 / 2,050), from NEW_TABLE_FROM.
LEGACY_BRACKETS = [("0", "0", "0"), ("600", "10", "60"), ("1650", "15", "142.50"), ("3200", "20", "302.50"),
                   ("5250", "25", "565"), ("7800", "30", "955"), ("10900", "35", "1500")]
DEFAULT_BRACKETS = [("0", "0", "0"), ("2000.01", "15", "300"), ("4000.01", "20", "500"), ("7000.01", "25", "850"),
                    ("10000.01", "30", "1350"), ("14000.01", "35", "2050")]
NEW_TABLE_FROM = date(2025, 7, 8)


def _seed(org, rows, effective_from):
    TaxBracket.objects.bulk_create([TaxBracket(organization=org, lower=D(a), rate=D(b), deduction=D(c), is_default=True, effective_from=effective_from)
                                    for a, b, c in rows])


def ensure_brackets(org, on=None):
    """The tax table in force on `on` (default today). Payroll ALWAYS reads this live table: whatever finance last saved is what is used.
    A company that still has only the old built-in table gets the 2025 table added (as a new version from NEW_TABLE_FROM); older months keep the old one."""
    if not TaxBracket.objects.filter(organization=org).exists():
        _seed(org, LEGACY_BRACKETS, date(2000, 1, 1))
        _seed(org, DEFAULT_BRACKETS, NEW_TABLE_FROM)
    elif not TaxBracket.objects.filter(organization=org, effective_from__gte=NEW_TABLE_FROM).exists() \
            and not TaxBracket.objects.filter(organization=org, is_default=False).exists():
        _seed(org, DEFAULT_BRACKETS, NEW_TABLE_FROM)
    on = on or date.today()
    versions = TaxBracket.objects.filter(organization=org).values_list("effective_from", flat=True).distinct().order_by("effective_from")
    versions = list(versions)
    use = max((v for v in versions if v <= on), default=versions[0])      # a month before the first table: the oldest table we have
    return list(TaxBracket.objects.filter(organization=org, effective_from=use).order_by("lower"))


def table_warnings(org, on):
    """Plain-language warnings about the tax table a payroll month would use."""
    rows = ensure_brackets(org, on)
    out = []
    if all(r.is_default for r in rows):
        out.append("The income-tax table is still the built-in starting table. Have it confirmed against the current law (HR → Tax & pension) before paying real salaries.")
    if rows and (on - rows[0].effective_from).days > 730:
        out.append(f"The income-tax table in use took effect on {rows[0].effective_from:%d %b %Y}. If the law changed since, add the new table with its effective date.")
    return out


def tax_for(org, taxable, on=None) -> Decimal:
    taxable = D(taxable)
    chosen = None
    for b in ensure_brackets(org, on):
        if taxable >= b.lower:
            chosen = b
    if chosen is None:
        return ZERO
    return max(ZERO, q2(taxable * chosen.rate / 100 - chosen.deduction))


def next_employee_no(org):
    Organization.objects.select_for_update().get(pk=org.pk)
    nums = [int(e[4:]) for e in Employee.objects.filter(organization=org, employee_no__startswith="EMP-").values_list("employee_no", flat=True) if e[4:].isdigit()]
    return f"EMP-{(max(nums) if nums else 0) + 1:04d}"


def month_factor(emp, year, month):
    """Share of the month the employee was employed (hired or left part-way through the month = pay for the days worked)."""
    n = calendar.monthrange(year, month)[1]
    first, last = date(year, month, 1), date(year, month, n)
    a = max(first, emp.hire_date)
    b = min(last, emp.end_date) if emp.end_date else last
    return D((b - a).days + 1) / D(n) if b >= a else D(0)


def component_amounts(emp, basic_full=None):
    """The employee's active pay components at the full-month amount: [(component, amount)]. A percent component is a share of basic salary."""
    out = []
    for ec in EmployeeComponent.objects.filter(employee=emp, component__is_active=True).select_related("component").order_by("component__kind", "component__name"):
        c = ec.component
        base = D(emp.basic_salary if basic_full is None else basic_full)
        amt = q2(base * D(ec.amount) / 100) if c.calc == "percent_basic" else q2(ec.amount)
        out.append((c, amt))
    return out


def calc(org, emp, overtime=0, other_deduction=0, on=None, factor=1) -> dict:
    """Pay figures for one employee for one month."""
    ee_pct, er_pct = D(get_setting(org, "hr.pension_employee_percent")), D(get_setting(org, "hr.pension_employer_percent"))
    factor = D(factor)
    basic, tax_all, free_all = q2(D(emp.basic_salary) * factor), q2(D(emp.allowance_taxable) * factor), q2(D(emp.allowance_nontaxable) * factor)
    overtime, other_deduction = q2(overtime or 0), q2(other_deduction or 0)
    if overtime < 0 or other_deduction < 0:
        raise DomainError("Overtime and other deductions cannot be negative.")
    # the company's own pay components (earning / deduction, taxable or not), applied automatically
    comp_rows, earn_tax, earn_free, earn_pension, ded_pre, ded_post = [], ZERO, ZERO, ZERO, ZERO, ZERO
    for c, full in component_amounts(emp):
        amt = q2(full * factor)
        if amt == 0:
            continue
        comp_rows.append({"id": c.id, "name": c.name, "kind": c.kind, "taxable": c.taxable, "amount": str(amt)})
        if c.kind == "earning":
            if c.taxable:
                earn_tax += amt
            else:
                earn_free += amt
            if c.pension_applies:
                earn_pension += amt
        elif c.taxable:
            ded_pre += amt
        else:
            ded_post += amt
    comp_earn, comp_ded = earn_tax + earn_free, ded_pre + ded_post
    gross = basic + tax_all + free_all + overtime + comp_earn
    ee = q2((basic + earn_pension) * ee_pct / 100) if emp.pension_applies else ZERO
    er = q2((basic + earn_pension) * er_pct / 100) if emp.pension_applies else ZERO
    taxable = basic + tax_all + overtime + earn_tax - ded_pre
    if get_setting(org, "hr.pension_reduces_taxable"):
        taxable -= ee
    taxable = max(ZERO, taxable)
    tax = tax_for(org, taxable, on)
    net = gross - tax - ee - other_deduction - comp_ded
    if net < 0:
        raise DomainError(f"{emp.full_name}: deductions are larger than the pay.")
    return dict(basic=q2(basic), allowance_taxable=q2(tax_all), allowance_nontaxable=q2(free_all), overtime=overtime, other_deduction=other_deduction,
                component_earnings=q2(comp_earn), component_deductions=q2(comp_ded), components=comp_rows,
                gross=q2(gross), taxable_income=q2(taxable), income_tax=tax, employee_pension=ee, employer_pension=er, net_pay=q2(net))


def save_employee_components(emp, rows):
    """Store the employee's amount for each pay component sent as [{component: id, amount: n}]. Components not sent are left as they are."""
    if rows is None:
        return
    if not isinstance(rows, list):
        raise DomainError("Pay components must be a list.")
    from .models import PayComponent
    valid = {c.id: c for c in PayComponent.objects.filter(organization=emp.organization)}
    for r in rows:
        try:
            cid, amt = int(r["component"]), D(str(r.get("amount") or 0))
        except Exception:
            raise DomainError("Every pay component needs a number.")
        if cid not in valid:
            raise DomainError("Unknown pay component.")
        if amt < 0:
            raise DomainError(f"{valid[cid].name} cannot be negative.")
        if valid[cid].calc == "percent_basic" and amt > 100:
            raise DomainError(f"{valid[cid].name} is a percent and cannot be more than 100.")
        EmployeeComponent.objects.update_or_create(employee=emp, component_id=cid, defaults={"organization": emp.organization, "amount": amt})


def give_defaults_to_employee(emp):
    """A new employee starts with each active component's default amount (HR can change it on the record)."""
    from .models import PayComponent
    for c in PayComponent.objects.filter(organization=emp.organization, is_active=True, default_amount__gt=0):
        EmployeeComponent.objects.get_or_create(employee=emp, component=c, defaults={"organization": emp.organization, "amount": c.default_amount})


def give_component_to_everyone(comp):
    """A new component appears on every current employee's record at its default amount."""
    if comp.default_amount > 0:
        for e in Employee.objects.filter(organization=comp.organization).exclude(status="terminated"):
            EmployeeComponent.objects.get_or_create(employee=e, component=comp, defaults={"organization": comp.organization, "amount": comp.default_amount})


def component_used_in_payroll(comp):
    for rows in PayrollLine.objects.filter(organization=comp.organization).exclude(components=[]).values_list("components", flat=True):
        if any(r.get("id") == comp.id for r in rows):
            return True
    return False


def _totals(run):
    ls = list(run.lines.all())
    run.gross = sum((l.gross for l in ls), ZERO)
    run.income_tax = sum((l.income_tax for l in ls), ZERO)
    run.employee_pension = sum((l.employee_pension for l in ls), ZERO)
    run.employer_pension = sum((l.employer_pension for l in ls), ZERO)
    run.other_deductions = sum((l.other_deduction + l.component_deductions for l in ls), ZERO)
    run.net_pay = sum((l.net_pay for l in ls), ZERO)
    run.save(update_fields=["gross", "income_tax", "employee_pension", "employer_pension", "other_deductions", "net_pay"])


@transaction.atomic
def create_run(org, year, month, user, unit=None):
    year, month = int(year), int(month)
    if not (1 <= month <= 12 and 2000 <= year <= 2100):
        raise DomainError("Choose a valid month and year.")
    if PayrollRun.objects.filter(organization=org, year=year, month=month, unit=unit).exists():
        raise DomainError("A payroll for this month already exists. Open it from the list.")
    if unit is None and HrUnit.objects.filter(organization=org, is_active=True).exists() and Employee.objects.filter(organization=org, unit__isnull=False).exists():
        raise DomainError("This company has separate HR units. Choose the unit to run payroll for.")
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    emps = Employee.objects.filter(organization=org, hire_date__lte=last).exclude(status="terminated").order_by("employee_no")
    if unit is not None:
        emps = emps.filter(unit=unit)
    emps = [e for e in emps if e.end_date is None or e.end_date >= first]
    if not emps:
        raise DomainError("There are no active employees to pay for this month.")
    run = PayrollRun.objects.create(organization=org, number=f"PAY-{year}-{month:02d}" + (f"-{unit.code.upper()}" if unit else ""), year=year, month=month, unit=unit, created_by=user)
    skipped = []
    for e in emps:
        try:
            figures = calc(org, e, on=last, factor=month_factor(e, year, month))
        except DomainError as err:                       # one person with a problem must not block everybody else's salary
            skipped.append({"employee_no": e.employee_no, "name": e.full_name, "reason": str(err)})
            continue
        PayrollLine.objects.create(organization=org, run=run, employee=e, employee_no=e.employee_no, employee_name=e.full_name, **figures)
    if not run.lines.exists():
        raise DomainError("No employee could be paid: " + "; ".join(x["reason"] for x in skipped))
    run.skipped = skipped
    run.save(update_fields=["skipped"])
    _totals(run)
    record_audit(user, "payroll.create", run, month=f"{year}-{month:02d}", employees=len(emps))
    return run


@transaction.atomic
def update_line(line, overtime, other_deduction, user):
    run = PayrollRun.objects.select_for_update().get(pk=line.run_id)
    if run.status != "draft":
        raise DomainError("Only a draft payroll can be changed.")
    for k, v in calc(run.organization, line.employee, overtime, other_deduction, on=_last_day(run), factor=month_factor(line.employee, run.year, run.month)).items():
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


def _dims(run):
    """Ledger dimensions for a unit's payroll journals: the unit's property, when one is set."""
    return {"property": run.unit.property} if run.unit_id and run.unit.property_id else {}


def unit_scope(user, qs, field="unit"):
    """HR staff who are assigned to one or more units see only those units' records; everyone else sees all."""
    mine = list(user.hr_units.values_list("pk", flat=True)) if getattr(user, "pk", None) else []
    return qs.filter(**{f"{field}__in": mine}) if mine else qs


def _last_day(run):
    return date(run.year, run.month, calendar.monthrange(run.year, run.month)[1])


@transaction.atomic
def approve_run(run, user):
    run = PayrollRun.objects.select_for_update().get(pk=run.pk)
    if run.status != "draft":
        raise DomainError("This payroll is already approved.")
    if not run.lines.exists():
        raise DomainError("The payroll has no employees.")
    # Re-read the live pay settings and tax table, so a table edited after this draft was made is what gets posted.
    for line in run.lines.select_related("employee"):
        for k, v in calc(run.organization, line.employee, line.overtime, line.other_deduction, on=_last_day(run), factor=month_factor(line.employee, run.year, run.month)).items():
            setattr(line, k, v)
        line.save()
    _totals(run)
    run.refresh_from_db()
    gross_pay = run.gross
    run.status = "approved"                      # while posting, this payroll counts as pending: a rule upgrade must wait until it is remitted
    run.save(update_fields=["status"])
    je = rules.post_event(run.organization, "payroll.approve", _last_day(run),
                          [{"role": "salary", "amount": gross_pay}, {"role": "employer_pension", "amount": run.employer_pension},
                           {"role": "paye", "amount": run.income_tax}, {"role": "pension", "amount": run.employee_pension + run.employer_pension},
                           {"role": "employee_pension", "amount": run.employee_pension}, {"role": "employer_pension_payable", "amount": run.employer_pension},
                           {"role": "deductions", "amount": run.other_deductions}, {"role": "net", "amount": run.net_pay}],
                          memo=f"Payroll {run.number}", dims=_dims(run), user=user, source_type="payroll", source_id=run.number, idempotency_key=f"payroll-approve-{run.pk}")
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
                          memo=f"Salaries {run.number}", dims=_dims(run), user=user, source_type="payroll_pay", source_id=run.number, idempotency_key=f"payroll-pay-{run.pk}")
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
                           {"role": "employee_pension", "amount": run.employee_pension}, {"role": "employer_pension_payable", "amount": run.employer_pension},
                           {"role": "settlement", "amount": total, "account": rules.method_account(run.organization, method)}],
                          memo=f"Tax and pension {run.number}", dims=_dims(run), user=user, source_type="payroll_remit", source_id=run.number, idempotency_key=f"payroll-remit-{run.pk}")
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
