from django.db import models
from django.db.models import Q

from apps.core.models import OrgScopedModel


class Tenant(OrgScopedModel):
    class Kind(models.TextChoices):
        INDIVIDUAL = "individual", "Individual"
        SOLE = "sole_proprietor", "Sole proprietorship"
        PRIVATE = "private_company", "Private company"
        SHARE = "share_company", "Share company"
        INTERNATIONAL = "international", "International organization"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending approval"
        APPROVED = "approved", "Approved"
        SUSPENDED = "suspended", "Suspended"

    legal_name = models.CharField(max_length=200)
    trade_name = models.CharField(max_length=200, blank=True)
    kind = models.CharField(max_length=20, default=Kind.PRIVATE)   # open pick-list
    tin = models.CharField("TIN", max_length=30, blank=True)
    business_reg_no = models.CharField(max_length=50, blank=True)
    vat_reg_no = models.CharField(max_length=50, blank=True)
    contact_person = models.CharField(max_length=150, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    address = models.CharField(max_length=300, blank=True)
    business_sector = models.CharField(max_length=100, blank=True)
    emergency_contact = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["legal_name"]
        constraints = [models.UniqueConstraint(fields=["organization", "tin"], condition=~Q(tin=""),
                                               name="uniq_tenant_tin")]

    def __str__(self):
        return self.trade_name or self.legal_name


class Lease(OrgScopedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        TERMINATED = "terminated", "Terminated"
        EXPIRED = "expired", "Expired"

    class Frequency(models.TextChoices):
        MONTHLY = "monthly", "Monthly"
        QUARTERLY = "quarterly", "Quarterly"
        ANNUAL = "annual", "Annual"

    contract_no = models.CharField(max_length=30)
    tenant = models.ForeignKey(Tenant, on_delete=models.PROTECT, related_name="leases")
    unit = models.ForeignKey("properties.Unit", on_delete=models.PROTECT, related_name="leases")
    start_date = models.DateField()
    end_date = models.DateField()
    rent_commencement_date = models.DateField()
    monthly_rent = models.DecimalField(max_digits=14, decimal_places=2)
    service_charge = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text="per month")
    security_deposit = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    deposit_received = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    deposit_settled = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    payment_frequency = models.CharField(max_length=30, default=Frequency.MONTHLY)   # open pick-list: a new frequency carries its length in months
    grace_days = models.PositiveIntegerField(default=5)
    escalation_percent = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    escalation_months = models.PositiveIntegerField(default=12, help_text="0 = no escalation")
    rent_free_months = models.PositiveIntegerField(default=0)
    vat_applicable = models.BooleanField(default=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    renewal_of = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="renewals")
    activated_at = models.DateTimeField(null=True, blank=True)
    terminated_at = models.DateField(null=True, blank=True)
    termination_reason = models.CharField(max_length=300, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "contract_no"], name="uniq_contract_no"),
            models.CheckConstraint(condition=Q(end_date__gt=models.F("start_date")), name="lease_dates_valid"),
        ]
        indexes = [models.Index(fields=["organization", "unit", "status"])]

    def save(self, *a, **k):
        self.organization_id = self.tenant.organization_id
        super().save(*a, **k)


class RentScheduleItem(OrgScopedModel):
    lease = models.ForeignKey(Lease, on_delete=models.CASCADE, related_name="schedule")
    period_start = models.DateField()
    period_end = models.DateField()
    due_date = models.DateField()
    rent_amount = models.DecimalField(max_digits=14, decimal_places=2)
    service_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    invoice = models.OneToOneField("billing.Invoice", null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="schedule_item")

    class Meta:
        ordering = ["period_start"]
        constraints = [models.UniqueConstraint(fields=["lease", "period_start"], name="uniq_schedule_period")]
