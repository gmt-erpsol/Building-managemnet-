from django.db import models
from django.db.models import F, Q

from apps.core.models import OrgScopedModel, User


class Meter(OrgScopedModel):
    class Kind(models.TextChoices):
        ELECTRICITY = "electricity", "Electricity"
        WATER = "water", "Water"
        GAS = "gas", "Gas"
        OTHER = "other", "Other"

    property = models.ForeignKey("properties.Property", on_delete=models.PROTECT, related_name="meters")
    unit = models.ForeignKey("properties.Unit", null=True, blank=True, on_delete=models.PROTECT, related_name="meters",
                             help_text="Leave empty for common-area / main meters (not billed to a tenant).")
    code = models.CharField(max_length=40)
    kind = models.CharField(max_length=30, default=Kind.ELECTRICITY)   # open pick-list
    uom = models.CharField("unit of measure", max_length=10, default="kWh")
    rate_per_unit = models.DecimalField(max_digits=12, decimal_places=4, default=0, help_text="Tenant tariff, tax-exclusive")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_meter_code")]

    def save(self, *a, **k):
        self.organization_id = self.property.organization_id
        super().save(*a, **k)

    def __str__(self):
        return self.code


class MeterReading(OrgScopedModel):
    meter = models.ForeignKey(Meter, on_delete=models.PROTECT, related_name="readings")
    date = models.DateField()
    reading = models.DecimalField(max_digits=14, decimal_places=3)
    consumption = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    note = models.CharField(max_length=200, blank=True)
    recorded_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.UniqueConstraint(fields=["meter", "date"], name="uniq_reading_per_day"),
                       models.CheckConstraint(condition=Q(reading__gte=0), name="reading_non_negative")]

    def save(self, *a, **k):
        self.organization_id = self.meter.organization_id
        super().save(*a, **k)


class MeterBill(OrgScopedModel):
    """The exact amount to charge the tenant for one meter and period, taken from the bill the utility office issued (or any amount the
    company decides). Used instead of readings when the office did not read the meter and billed an estimate."""
    meter = models.ForeignKey(Meter, on_delete=models.PROTECT, related_name="bills")
    period_start = models.DateField()
    period_end = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2, help_text="What the tenant is charged for the period, before the company's VAT")
    reference = models.CharField(max_length=60, blank=True, help_text="Utility office bill number")
    note = models.CharField(max_length=200, blank=True)
    recorded_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-period_end", "-id"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="meterbill_positive"),
                       models.CheckConstraint(condition=Q(period_end__gte=models.F("period_start")), name="meterbill_period_order")]

    def save(self, *a, **k):
        self.organization_id = self.meter.organization_id
        super().save(*a, **k)


class UtilityCharge(OrgScopedModel):
    reading = models.OneToOneField(MeterReading, null=True, blank=True, on_delete=models.PROTECT, related_name="charge")
    meter_bill = models.OneToOneField(MeterBill, null=True, blank=True, on_delete=models.PROTECT, related_name="charge")
    lease = models.ForeignKey("leasing.Lease", on_delete=models.PROTECT, related_name="utility_charges")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    description = models.CharField(max_length=200)
    invoice = models.ForeignKey("billing.Invoice", null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    def save(self, *a, **k):
        self.organization_id = self.lease.organization_id
        super().save(*a, **k)


class ServiceChargePool(OrgScopedModel):
    class Method(models.TextChoices):
        AREA = "area", "By leased area"
        EQUAL = "equal", "Equal per day occupied"
        FLAT = "flat", "Same amount per lease"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ALLOCATED = "allocated", "Allocated"

    property = models.ForeignKey("properties.Property", on_delete=models.PROTECT, related_name="charge_pools")
    name = models.CharField(max_length=200)
    period_start = models.DateField()
    period_end = models.DateField()
    total_cost = models.DecimalField(max_digits=14, decimal_places=2)
    method = models.CharField(max_length=8, choices=Method.choices, default=Method.AREA)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    allocated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-period_start", "-id"]
        constraints = [models.CheckConstraint(condition=Q(period_end__gte=F("period_start")), name="pool_dates_valid"),
                       models.CheckConstraint(condition=Q(total_cost__gt=0), name="pool_cost_positive")]

    def save(self, *a, **k):
        self.organization_id = self.property.organization_id
        super().save(*a, **k)


class ServiceChargeShare(OrgScopedModel):
    pool = models.ForeignKey(ServiceChargePool, on_delete=models.PROTECT, related_name="shares")
    lease = models.ForeignKey("leasing.Lease", on_delete=models.PROTECT, related_name="charge_shares")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    invoice = models.ForeignKey("billing.Invoice", null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["pool", "lease"], name="uniq_share_per_lease")]

    def save(self, *a, **k):
        self.organization_id = self.pool.organization_id
        super().save(*a, **k)
