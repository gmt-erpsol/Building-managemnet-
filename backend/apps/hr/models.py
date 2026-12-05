import datetime
from django.db import models
from django.db.models import Q

from apps.core.models import OrgScopedModel, User


class Department(OrgScopedModel):
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="uniq_department_name")]

    def __str__(self):
        return self.name


class HrUnit(OrgScopedModel):
    """A separate HR section inside one company, e.g. 'Hotel', 'Mall A', 'Mall B'. Each unit has its own employees and its own monthly payroll
    (journals are tagged with the unit's property). HR staff listed in `staff` see only their unit's people; staff in no unit see everyone."""
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=12, help_text="Short code used in payroll numbers, e.g. HOT")
    property = models.ForeignKey("properties.Property", null=True, blank=True, on_delete=models.SET_NULL, related_name="+", help_text="Optional: tag this unit's payroll journals with a property")
    staff = models.ManyToManyField(User, blank=True, related_name="hr_units", help_text="Users who manage this unit's HR")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="uniq_hrunit_name"),
                       models.UniqueConstraint(fields=["organization", "code"], name="uniq_hrunit_code")]

    def __str__(self):
        return self.name


class Employee(OrgScopedModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ON_LEAVE = "on_leave", "On leave"
        TERMINATED = "terminated", "Left the company"

    class Kind(models.TextChoices):
        PERMANENT = "permanent", "Permanent"
        CONTRACT = "contract", "Fixed-term contract"
        PART_TIME = "part_time", "Part-time"
        CASUAL = "casual", "Casual / daily"

    employee_no = models.CharField(max_length=30)
    full_name = models.CharField(max_length=160)
    gender = models.CharField(max_length=1, choices=[("M", "Male"), ("F", "Female")], blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    email = models.CharField(max_length=120, blank=True)
    address = models.CharField(max_length=250, blank=True)
    national_id = models.CharField(max_length=40, blank=True)
    tin = models.CharField("TIN", max_length=30, blank=True)
    pension_no = models.CharField(max_length=40, blank=True)
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.PROTECT, related_name="employees")
    unit = models.ForeignKey(HrUnit, null=True, blank=True, on_delete=models.PROTECT, related_name="employees", help_text="HR section (hotel, a mall...) the person belongs to")
    job_title = models.CharField(max_length=100, blank=True)
    employment_type = models.CharField(max_length=12, choices=Kind.choices, default=Kind.PERMANENT)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    hire_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    basic_salary = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text="per month")
    allowance_taxable = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text="per month, subject to income tax")
    allowance_nontaxable = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text="per month, not taxed")
    pension_applies = models.BooleanField(default=True)
    bank_name = models.CharField(max_length=100, blank=True)
    bank_account = models.CharField(max_length=60, blank=True)
    emergency_name = models.CharField(max_length=120, blank=True)
    emergency_phone = models.CharField(max_length=40, blank=True)
    annual_leave_days = models.PositiveIntegerField(default=16)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["employee_no"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "employee_no"], name="uniq_employee_no"),
            models.CheckConstraint(condition=Q(basic_salary__gte=0), name="employee_salary_nonneg"),
        ]

    def __str__(self):
        return f"{self.employee_no} {self.full_name}"


class LeaveRequest(OrgScopedModel):
    class Kind(models.TextChoices):
        ANNUAL = "annual", "Annual leave"
        SICK = "sick", "Sick leave"
        MATERNITY = "maternity", "Maternity / paternity"
        UNPAID = "unpaid", "Unpaid leave"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="leaves")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.ANNUAL)
    start_date = models.DateField()
    end_date = models.DateField()
    days = models.DecimalField(max_digits=5, decimal_places=1)
    reason = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    decided_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_date", "-id"]
        constraints = [models.CheckConstraint(condition=Q(end_date__gte=models.F("start_date")), name="leave_dates_valid")]


class AttendanceRecord(OrgScopedModel):
    class Status(models.TextChoices):
        PRESENT = "present", "Present"
        LATE = "late", "Late"
        ABSENT = "absent", "Absent"
        LEAVE = "leave", "On leave"
        OFF = "off", "Day off"

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="attendance")
    date = models.DateField()
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PRESENT)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-date", "employee__employee_no"]
        constraints = [models.UniqueConstraint(fields=["employee", "date"], name="one_attendance_per_day")]


class TaxBracket(OrgScopedModel):
    """Monthly employment income tax table: tax = taxable income x rate% - deduction, using the highest bracket whose `lower` is not above the income."""
    lower = models.DecimalField(max_digits=14, decimal_places=2)
    rate = models.DecimalField(max_digits=5, decimal_places=2, help_text="percent")
    deduction = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    effective_from = models.DateField(default=datetime.date(2000, 1, 1),
                                      help_text="This table applies to payroll months that end on or after this date. A newer table never changes older payrolls.")
    is_default = models.BooleanField(default=False, help_text="The built-in starting table, never edited by the company")

    class Meta:
        ordering = ["effective_from", "lower"]
        constraints = [models.UniqueConstraint(fields=["organization", "effective_from", "lower"], name="uniq_bracket_lower_v2")]


class PayrollRun(OrgScopedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"
        PAID = "paid", "Paid"

    number = models.CharField(max_length=30)
    year = models.PositiveIntegerField()
    month = models.PositiveIntegerField()
    unit = models.ForeignKey(HrUnit, null=True, blank=True, on_delete=models.PROTECT, related_name="runs")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    gross = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    income_tax = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    employee_pension = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    employer_pension = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    other_deductions = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    net_pay = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    approve_journal = models.ForeignKey("accounting.JournalEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    pay_journal = models.ForeignKey("accounting.JournalEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    remit_journal = models.ForeignKey("accounting.JournalEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    remitted_at = models.DateTimeField(null=True, blank=True)
    skipped = models.JSONField(default=list, blank=True, help_text="Employees left out of this run, with the reason")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-year", "-month"]
        constraints = [models.UniqueConstraint(fields=["organization", "year", "month"], condition=Q(unit__isnull=True), name="one_payroll_per_month"),
                       models.UniqueConstraint(fields=["organization", "unit", "year", "month"], condition=Q(unit__isnull=False), name="one_payroll_per_unit_month"),
                       models.UniqueConstraint(fields=["organization", "number"], name="uniq_payroll_number")]


class PayrollLine(OrgScopedModel):
    run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name="lines")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="payslips")
    employee_no = models.CharField(max_length=30)
    employee_name = models.CharField(max_length=160)
    basic = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    allowance_taxable = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    allowance_nontaxable = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    overtime = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    other_deduction = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    gross = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    taxable_income = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    income_tax = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    employee_pension = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    employer_pension = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    net_pay = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    component_earnings = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text="Extra earnings from the company's pay components")
    component_deductions = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text="Extra deductions from the company's pay components")
    components = models.JSONField(default=list, blank=True, help_text="Each pay component applied to this line: name, kind, taxable and amount")

    class Meta:
        ordering = ["employee_no"]
        constraints = [models.UniqueConstraint(fields=["run", "employee"], name="one_line_per_employee")]


class PayComponent(OrgScopedModel):
    """An extra salary component the company defines (earning or deduction). Every active component appears on the employee record and
    is applied automatically in every monthly payroll."""
    class Kind(models.TextChoices):
        EARNING = "earning", "Earning (added to pay)"
        DEDUCTION = "deduction", "Deduction (taken from pay)"

    class Calc(models.TextChoices):
        FIXED = "fixed", "Fixed amount per month"
        PERCENT = "percent_basic", "Percent of basic salary"

    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.EARNING)
    calc = models.CharField(max_length=14, choices=Calc.choices, default=Calc.FIXED)
    taxable = models.BooleanField(default=True, help_text="Earning: subject to income tax. Deduction: taken off before income tax is worked out.")
    pension_applies = models.BooleanField(default=False, help_text="Earning only: counts in the pay that pension is calculated on")
    default_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text="Given to every current employee when the component is created")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["kind", "name"]
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="uniq_pay_component_name"),
                       models.CheckConstraint(condition=Q(default_amount__gte=0), name="pay_component_default_nonneg")]

    def __str__(self):
        return self.name


class EmployeeComponent(OrgScopedModel):
    """The amount (or percent of basic) of one pay component for one employee."""
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="components")
    component = models.ForeignKey(PayComponent, on_delete=models.CASCADE, related_name="employee_values")
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["employee", "component"], name="one_value_per_employee_component"),
                       models.CheckConstraint(condition=Q(amount__gte=0), name="employee_component_nonneg")]
