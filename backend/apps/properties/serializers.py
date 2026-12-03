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

    def validate(self, attrs):
        """Occupied / available follow the leases. A person may block or release a unit (maintenance, renovation, closed...) but may not mark it
        occupied by hand, nor change the status of a unit that has an active lease."""
        new = attrs.get("status")
        if new is not None and (self.instance is None or new != self.instance.status):
            if new == Unit.Status.OCCUPIED:
                raise serializers.ValidationError({"status": "A unit becomes occupied when a lease is activated. Create and activate the lease instead."})
            if self.instance is not None:
                from apps.leasing.models import Lease
                if Lease.objects.filter(unit=self.instance, status="active").exists():
                    raise serializers.ValidationError({"status": "This unit has an active lease. Terminate the lease to free the unit."})
        return super().validate(attrs)


class FloorReclassificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = FloorReclassification
        fields = "__all__"


class ReclassifyInput(serializers.Serializer):
    usage = serializers.CharField()
    reason = serializers.CharField()
