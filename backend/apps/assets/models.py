import builtins

from django.db import models
from django.db.models import Q

from apps.core.models import OrgScopedModel


class DepreciationMethod(models.TextChoices):
    STRAIGHT_LINE = "straight_line", "Straight-line"
    DECLINING = "declining_balance", "Declining balance (fixed annual rate)"
    DOUBLE_DECLINING = "double_declining", "Double-declining balance"
    SUM_OF_YEARS = "sum_of_years", "Sum-of-the-years' digits"
    NONE = "none", "Not depreciated (land, work in progress)"


class AssetCategory(OrgScopedModel):
    """Depreciation SETUP. One row per class of asset (vehicles, computers, buildings...). Nothing is pre-filled: the company decides the
    method, life/rate and residual percentage according to its accounting policy and the tax rules that apply to it.
    A new asset copies these values; changing the class later does NOT rewrite assets already registered."""
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=100)
    method = models.CharField(max_length=20, choices=DepreciationMethod.choices, default=DepreciationMethod.STRAIGHT_LINE)
    life_months = models.PositiveIntegerField(null=True, blank=True, help_text="Useful life in months (straight-line, double-declining, sum-of-years)")
    rate_percent = models.DecimalField(max_digits=6, decimal_places=3, null=True, blank=True,
                                       help_text="Annual rate % (declining balance; for straight-line it can replace the life: life = 100 / rate years)")
    salvage_percent = models.DecimalField(max_digits=6, decimal_places=3, default=0, help_text="Residual value as % of cost")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_asset_category")]

    def __str__(self):
        return f"{self.code} · {self.name}"


class FixedAsset(OrgScopedModel):
    """Depreciated asset. The method and its parameters are copied from the asset class (or entered) when the asset is registered.
    Every method produces a month-by-month schedule that ends exactly at the salvage value (the last month absorbs rounding)."""
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    property = models.ForeignKey("properties.Property", null=True, blank=True, on_delete=models.PROTECT, related_name="assets")
    building = models.ForeignKey("properties.Building", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    floor = models.ForeignKey("properties.Floor", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    project = models.ForeignKey("construction.Project", null=True, blank=True, on_delete=models.PROTECT, related_name="assets")
    category = models.CharField(max_length=40, blank=True)
    asset_category = models.ForeignKey("assets.AssetCategory", null=True, blank=True, on_delete=models.PROTECT, related_name="assets")
    method = models.CharField(max_length=20, choices=DepreciationMethod.choices, default=DepreciationMethod.STRAIGHT_LINE)
    rate_percent = models.DecimalField(max_digits=6, decimal_places=3, null=True, blank=True)
    cost = models.DecimalField(max_digits=16, decimal_places=2)
    salvage_value = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    life_months = models.PositiveIntegerField()
    in_service_date = models.DateField(help_text="Depreciation starts in this month (full-month convention)")
    last_period_end = models.DateField(null=True, blank=True, help_text="Depreciation already booked up to this month end (opening assets)")
    accumulated = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    revised_months = models.PositiveIntegerField(default=0, help_text="Months already depreciated when the estimate (method/life/residual) was last revised; 0 = never revised")
    revised_base = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True, help_text="Net book value at that revision: the new schedule depreciates this amount going forward")
    is_active = models.BooleanField(default=True)
    disposed_on = models.DateField(null=True, blank=True)
    disposal_proceeds = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    disposal_gain = models.DecimalField(max_digits=16, decimal_places=2, default=0, help_text="Positive = gain, negative = loss")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_asset_code"),
                       models.CheckConstraint(condition=Q(cost__gt=0) & Q(salvage_value__gte=0) & Q(salvage_value__lt=models.F("cost")), name="asset_values_valid"),
                       models.CheckConstraint(condition=Q(life_months__gt=0), name="asset_life_positive")]

    @builtins.property
    def net_book_value(self):
        return self.cost - self.accumulated


class DepreciationEntry(OrgScopedModel):
    asset = models.ForeignKey(FixedAsset, on_delete=models.PROTECT, related_name="entries")
    period_end = models.DateField()
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    journal = models.ForeignKey("accounting.JournalEntry", null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-period_end", "-id"]
        constraints = [models.UniqueConstraint(fields=["asset", "period_end"], name="uniq_dep_period"),
                       models.CheckConstraint(condition=Q(amount__gt=0), name="dep_positive")]
