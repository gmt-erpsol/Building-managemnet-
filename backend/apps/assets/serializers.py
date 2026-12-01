from rest_framework import serializers

from .models import DepreciationEntry, FixedAsset


class AssetSerializer(serializers.ModelSerializer):
    net_book_value = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)
    property_name = serializers.CharField(source="property.name", read_only=True, default="")
    project_code = serializers.CharField(source="project.code", read_only=True, default="")

    class Meta:
        model = FixedAsset
        fields = ["id", "code", "name", "property", "property_name", "project", "project_code", "category", "cost", "salvage_value", "life_months",
                  "building", "floor", "in_service_date", "last_period_end", "accumulated", "net_book_value", "is_active", "disposed_on", "disposal_proceeds", "disposal_gain"]
        read_only_fields = fields


class EntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = DepreciationEntry
        fields = ["id", "period_end", "amount"]
