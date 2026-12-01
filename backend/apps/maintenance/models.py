import builtins
from django.db import models
from django.db.models import Q

from apps.core.models import OrgScopedModel, User


class WorkOrder(OrgScopedModel):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ASSIGNED = "assigned", "Assigned"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"
        CLOSED = "closed", "Closed"
        CANCELLED = "cancelled", "Cancelled"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        NORMAL = "normal", "Normal"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    class Category(models.TextChoices):
        ELECTRICAL = "electrical", "Electrical"
        PLUMBING = "plumbing", "Plumbing"
        HVAC = "hvac", "HVAC / cooling"
        LIFT = "lift", "Lift / escalator"
        CLEANING = "cleaning", "Cleaning"
        SECURITY = "security", "Security"
        STRUCTURAL = "structural", "Structural / civil"
        OTHER = "other", "Other"

    number = models.CharField(max_length=30)
    property = models.ForeignKey("properties.Property", on_delete=models.PROTECT, related_name="work_orders")
    unit = models.ForeignKey("properties.Unit", null=True, blank=True, on_delete=models.PROTECT, related_name="work_orders")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=12, choices=Category.choices, default=Category.OTHER)
    priority = models.CharField(max_length=8, choices=Priority.choices, default=Priority.NORMAL)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    channel = models.CharField(max_length=10, default="staff", help_text="staff | portal | preventive")
    requested_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    assigned_to = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_orders")
    due_date = models.DateField(null=True, blank=True)
    labor_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    material_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    charge_tenant = models.BooleanField(default=False, help_text="Re-bill the cost to the tenant occupying the unit")
    recharge_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    recharge_invoice = models.ForeignKey("billing.Invoice", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    resolution = models.TextField(blank=True)
    journal = models.ForeignKey("accounting.JournalEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="uniq_wo_number"),
                       models.CheckConstraint(condition=Q(labor_cost__gte=0) & Q(material_cost__gte=0), name="wo_cost_non_negative")]

    def save(self, *a, **k):
        self.organization_id = self.property.organization_id
        super().save(*a, **k)

    @builtins.property
    def total_cost(self):
        return self.labor_cost + self.material_cost


class PreventiveTask(OrgScopedModel):
    property = models.ForeignKey("properties.Property", on_delete=models.PROTECT, related_name="preventive_tasks")
    unit = models.ForeignKey("properties.Unit", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    title = models.CharField(max_length=200)
    category = models.CharField(max_length=12, choices=WorkOrder.Category.choices, default=WorkOrder.Category.OTHER)
    priority = models.CharField(max_length=8, choices=WorkOrder.Priority.choices, default=WorkOrder.Priority.NORMAL)
    every_days = models.PositiveIntegerField()
    next_due = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(every_days__gt=0), name="preventive_interval_positive")]

    def save(self, *a, **k):
        self.organization_id = self.property.organization_id
        super().save(*a, **k)
