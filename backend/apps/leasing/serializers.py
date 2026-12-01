from django.db import transaction
from rest_framework import serializers

from apps.core.api import OrgModelSerializer
from apps.core.numbering import next_number

from .models import Lease, RentScheduleItem, Tenant


class TenantSerializer(OrgModelSerializer):
    display_name = serializers.SerializerMethodField()

    class Meta:
        model = Tenant
        fields = "__all__"
        read_only_fields = ("organization", "status")

    def get_display_name(self, t):
        return str(t)


class ScheduleItemSerializer(serializers.ModelSerializer):
    invoice_number = serializers.CharField(source="invoice.number", read_only=True, default=None)

    class Meta:
        model = RentScheduleItem
        fields = ["id", "period_start", "period_end", "due_date", "rent_amount", "service_amount", "invoice", "invoice_number"]


class LeaseSerializer(OrgModelSerializer):
    tenant_name = serializers.SerializerMethodField()
    unit_code = serializers.SerializerMethodField()

    class Meta:
        model = Lease
        fields = "__all__"
        read_only_fields = ("organization", "contract_no", "status", "activated_at", "terminated_at",
                            "termination_reason", "deposit_received", "deposit_settled", "renewal_of")

    def get_tenant_name(self, l):
        return str(l.tenant)

    def get_unit_code(self, l):
        return f"{l.unit.floor.building.code}-{l.unit.code}"

    def validate(self, attrs):
        s, e = attrs.get("start_date"), attrs.get("end_date")
        if s and e and e <= s:
            raise serializers.ValidationError({"end_date": "End date must be after the start date."})
        return super().validate(attrs)

    def create(self, validated):
        org = self.context["request"].user.organization
        with transaction.atomic():
            validated["contract_no"] = next_number(org, Lease, "contract_no", "LS", validated["start_date"].year)
            return super().create(validated)

    def update(self, inst, validated):
        if inst.status != Lease.Status.DRAFT:
            raise serializers.ValidationError("Only draft leases can be edited. Use amendments/renewal.")
        return super().update(inst, validated)
