from rest_framework import serializers

from apps.core.api import OrgModelSerializer

from .models import Building, Floor, FloorReclassification, Property, Unit, Zone


class PropertySerializer(OrgModelSerializer):
    class Meta:
        model = Property
        fields = "__all__"
        read_only_fields = ("organization",)


class BuildingSerializer(OrgModelSerializer):
    class Meta:
        model = Building
        fields = "__all__"
        read_only_fields = ("organization",)


class FloorSerializer(OrgModelSerializer):
    class Meta:
        model = Floor
        fields = "__all__"
        read_only_fields = ("organization", "intended_usage")  # changed only via reclassify workflow

    def create(self, validated):
        usage = self.initial_data.get("intended_usage")
        obj = super().create(validated)
        if usage and usage != obj.intended_usage and usage in dict(Floor._meta.get_field("intended_usage").choices):
            obj.intended_usage = usage  # initial usage may be set at creation
            obj.save(update_fields=["intended_usage"])
        return obj


class ZoneSerializer(OrgModelSerializer):
    class Meta:
        model = Zone
        fields = "__all__"
        read_only_fields = ("organization",)


class UnitSerializer(OrgModelSerializer):
    class Meta:
        model = Unit
        fields = "__all__"
        read_only_fields = ("organization",)


class FloorReclassificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = FloorReclassification
        fields = "__all__"


class ReclassifyInput(serializers.Serializer):
    usage = serializers.CharField()
    reason = serializers.CharField()
