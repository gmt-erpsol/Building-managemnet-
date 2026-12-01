import builtins

from django.db import models
from django.db.models import Q

from apps.core.models import OrgScopedModel


class FixedAsset(OrgScopedModel):
    """Straight-line depreciated asset. Monthly charge = (cost - salvage) / life, the final month absorbs rounding so the total is exact."""
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    property = models.ForeignKey("properties.Property", null=True, blank=True, on_delete=models.PROTECT, related_name="assets")
    building = models.ForeignKey("properties.Building", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    floor = models.ForeignKey("properties.Floor", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    project = models.ForeignKey("construction.Project", null=True, blank=True, on_delete=models.PROTECT, related_name="assets")
    category = models.CharField(max_length=40, blank=True)
    cost = models.DecimalField(max_digits=16, decimal_places=2)
    salvage_value = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    life_months = models.PositiveIntegerField()
    in_service_date = models.DateField(help_text="Depreciation starts in this month (full-month convention)")
    last_period_end = models.DateField(null=True, blank=True, help_text="Depreciation already booked up to this month end (opening assets)")
    accumulated = models.DecimalField(max_digits=16, decimal_places=2, default=0)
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
