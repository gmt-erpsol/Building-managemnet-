from decimal import Decimal

from django.db import models
from django.db.models import Q

from apps.core.models import OrgScopedModel, User


class CostCode(OrgScopedModel):
    """Cost code in the company's own work breakdown structure. `capitalizable` is the policy default for costs booked to the code."""
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    category = models.CharField(max_length=20, default="other")
    capitalizable = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_costcode")]

    def __str__(self):
        return f"{self.code} {self.name}"


class Project(OrgScopedModel):
    class Kind(models.TextChoices):
        NEW_BUILD = "new_build", "New building"
        VERTICAL = "vertical_expansion", "Vertical expansion (new floors)"
        RENOVATION = "renovation", "Renovation / fit-out"

    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"
        CAPITALIZED = "capitalized", "Capitalized"
        CANCELLED = "cancelled", "Cancelled"

    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    property = models.ForeignKey("properties.Property", on_delete=models.PROTECT, related_name="projects")
    building = models.ForeignKey("properties.Building", null=True, blank=True, on_delete=models.PROTECT, related_name="projects")
    floor = models.ForeignKey("properties.Floor", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.VERTICAL)
    budget = models.DecimalField(max_digits=16, decimal_places=2)
    original_budget = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True, help_text="Budget first approved; the budget field is the revised figure")
    estimate_to_complete = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True, help_text="Manager's estimate of the cost still to come")
    capitalization_reviewed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    capitalization_reviewed_at = models.DateTimeField(null=True, blank=True)
    allow_overrun = models.BooleanField(default=False, help_text="Allow costs above budget (manager decision)")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PLANNED)
    percent_complete = models.PositiveIntegerField(default=0)
    start_date = models.DateField(null=True, blank=True)
    planned_end = models.DateField(null=True, blank=True)
    manager = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    capitalized_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    capitalized_at = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_project_code"),
                       models.CheckConstraint(condition=Q(budget__gt=0), name="project_budget_positive"),
                       models.CheckConstraint(condition=Q(percent_complete__lte=100), name="project_percent_max")]

    def save(self, *a, **k):
        self.organization_id = self.property.organization_id
        if self.original_budget is None:
            self.original_budget = self.budget
        super().save(*a, **k)

    def __str__(self):
        return f"{self.code} {self.name}"


class CostEntry(OrgScopedModel):
    class Category(models.TextChoices):
        MATERIALS = "materials", "Materials"
        LABOUR = "labour", "Labour"
        CONTRACTOR = "contractor", "Contractor"
        EQUIPMENT = "equipment", "Equipment"
        PROFESSIONAL = "professional", "Professional fees"
        PERMITS = "permits", "Permits and regulatory"
        TRANSPORT = "transport", "Transport and logistics"
        SITE_OVERHEAD = "site_overhead", "Site overhead"
        GENERAL_OVERHEAD = "general_overhead", "General overhead"
        CONTINGENCY = "contingency", "Contingency"
        OTHER = "other", "Other"

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="costs")
    cost_code = models.ForeignKey(CostCode, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    work_package = models.ForeignKey("WorkPackage", null=True, blank=True, on_delete=models.SET_NULL, related_name="costs", help_text="Project phase")
    cost_center = models.ForeignKey("accounting.CostCenter", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    date = models.DateField()
    description = models.CharField(max_length=300)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER)
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    retention_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    capitalizable = models.BooleanField(default=True)
    supplier = models.CharField(max_length=200, blank=True)
    settled_by = models.CharField(max_length=10, default="payable", help_text="payable | cash | bank")
    paid = models.DecimalField(max_digits=16, decimal_places=2, default=0, help_text="Part of the payable amount (excluding retention) already paid")
    retention_released = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    source = models.CharField(max_length=12, default="direct", help_text="direct | procurement")
    journal = models.ForeignKey("accounting.JournalEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.CheckConstraint(condition=~Q(amount=0), name="costentry_nonzero"),
                       models.CheckConstraint(condition=Q(paid__gte=0) & Q(retention_released__gte=0), name="costentry_paid_valid")]

    def save(self, *a, **k):
        self.organization_id = self.project.organization_id
        super().save(*a, **k)

    @property
    def _direct_payable(self):
        """Only costs entered directly on the project are paid from the project; supplier-bill costs are paid through Supplier Bills."""
        return self.settled_by == "payable" and self.source == "direct"

    @property
    def retention_amount(self):
        return (self.amount * self.retention_percent / 100).quantize(Decimal("0.01"))

    @property
    def payable_amount(self):
        return self.amount - self.retention_amount if self._direct_payable else Decimal("0")

    @property
    def outstanding(self):
        return self.payable_amount - self.paid

    @property
    def retention_held(self):
        return (self.retention_amount - self.retention_released) if self._direct_payable else Decimal("0")


class ProgressUpdate(OrgScopedModel):
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="progress")
    date = models.DateField()
    percent = models.PositiveIntegerField()
    note = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.CheckConstraint(condition=Q(percent__lte=100), name="progress_percent_max")]

    def save(self, *a, **k):
        self.organization_id = self.project.organization_id
        super().save(*a, **k)


class WorkPackage(OrgScopedModel):
    """A piece of the work breakdown structure: drawn as a bar on the project Gantt chart."""
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="packages")
    name = models.CharField(max_length=200)
    contractor = models.CharField(max_length=150, blank=True)
    start_date = models.DateField()
    end_date = models.DateField()
    percent_complete = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["start_date", "id"]
        constraints = [models.CheckConstraint(condition=Q(percent_complete__lte=100), name="package_percent_max"),
                       models.CheckConstraint(condition=Q(end_date__gte=models.F("start_date")), name="package_dates_valid")]

    def save(self, *a, **k):
        self.organization_id = self.project.organization_id
        super().save(*a, **k)


class Milestone(OrgScopedModel):
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="milestones")
    name = models.CharField(max_length=200)
    due_date = models.DateField()
    achieved_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["due_date", "id"]

    def save(self, *a, **k):
        self.organization_id = self.project.organization_id
        super().save(*a, **k)


class CostAllocation(OrgScopedModel):
    """How a project cost is shared over buildings, floors, units and cost centres (direct, percentage, quantity or area basis)."""
    cost = models.ForeignKey(CostEntry, on_delete=models.CASCADE, related_name="allocations")
    building = models.ForeignKey("properties.Building", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    floor = models.ForeignKey("properties.Floor", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    unit = models.ForeignKey("properties.Unit", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    cost_center = models.ForeignKey("accounting.CostCenter", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    basis = models.CharField(max_length=12, default="direct")
    percent = models.DecimalField(max_digits=7, decimal_places=4)
    amount = models.DecimalField(max_digits=16, decimal_places=2)

    class Meta:
        ordering = ["id"]
