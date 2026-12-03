from rest_framework import serializers

from apps.core.api import OrgModelSerializer

from .models import AssetCategory, DepreciationEntry, DepreciationMethod, FixedAsset


class AssetSerializer(serializers.ModelSerializer):
    net_book_value = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)
    property_name = serializers.CharField(source="property.name", read_only=True, default="")
    project_code = serializers.CharField(source="project.code", read_only=True, default="")

    class Meta:
        model = FixedAsset
        fields = ["id", "code", "name", "property", "property_name", "project", "project_code", "category", "asset_category", "method", "rate_percent", "cost", "salvage_value", "life_months",
                  "building", "floor", "in_service_date", "last_period_end", "accumulated", "net_book_value", "revised_months", "revised_base", "is_active", "disposed_on", "disposal_proceeds", "disposal_gain"]
        read_only_fields = fields


class EntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = DepreciationEntry
        fields = ["id", "period_end", "amount"]


class AssetCategorySerializer(OrgModelSerializer):
    asset_count = serializers.IntegerField(source="assets.count", read_only=True)
    method_label = serializers.CharField(source="get_method_display", read_only=True)

    class Meta:
        model = AssetCategory
        fields = ["id", "code", "name", "method", "method_label", "life_months", "rate_percent", "salvage_percent", "is_active", "asset_count"]

    def validate(self, a):
        from .services import validate_method
        g = lambda k: a.get(k, getattr(self.instance, k, None))
        m, life, rate, salv = g("method"), g("life_months"), g("rate_percent"), g("salvage_percent")
        from apps.core.exceptions import DomainError
        try:
            validate_method(m, life, rate)
        except DomainError as e:
            raise serializers.ValidationError(str(e))
        if m in ("double_declining", "sum_of_years") and not life:
            raise serializers.ValidationError({"life_months": "This method needs a useful life in months."})
        if m == "straight_line" and not (life or rate):
            raise serializers.ValidationError({"life_months": "Enter a useful life (months) or an annual rate."})
        if salv is not None and not (0 <= salv < 100):
            raise serializers.ValidationError({"salvage_percent": "Residual value must be from 0 up to (not including) 100 %."})
        if life and not (1 <= life <= 1200):
            raise serializers.ValidationError({"life_months": "Useful life must be between 1 and 1200 months."})
        return super().validate(a)
