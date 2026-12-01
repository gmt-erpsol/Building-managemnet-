from rest_framework import serializers

from apps.core.api import OrgModelSerializer
from apps.core.serializers_util import plain

from . import services
from .models import PreventiveTask, WorkOrder

PreventiveSerializer = plain(PreventiveTask)


class WorkOrderSerializer(OrgModelSerializer):
    property_name = serializers.CharField(source="property.name", read_only=True)
    unit_code = serializers.CharField(source="unit.code", read_only=True, default=None)
    assigned_name = serializers.CharField(source="assigned_to.username", read_only=True, default=None)
    total_cost = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = WorkOrder
        fields = ["id", "number", "property", "property_name", "unit", "unit_code", "title", "description", "category", "priority",
                  "status", "channel", "assigned_to", "assigned_name", "due_date", "labor_cost", "material_cost", "total_cost",
                  "charge_tenant", "recharge_amount", "recharge_invoice", "resolution", "created_at", "completed_at"]
        read_only_fields = ["number", "status", "channel", "assigned_to", "labor_cost", "material_cost", "recharge_invoice",
                            "resolution", "completed_at"]

    def create(self, v):
        req = self.context["request"]
        return services.create_work_order(org=req.user.organization, user=req.user, **{k: v.get(k) for k in
                                          ("property", "unit", "title", "description", "category", "priority", "due_date")
                                          if k in v}, charge_tenant=v.get("charge_tenant", False),
                                          recharge_amount=v.get("recharge_amount", 0))

    def update(self, inst, v):
        if inst.status not in ("open", "assigned"):
            raise serializers.ValidationError("Only open work orders can be edited.")
        return super().update(inst, v)
