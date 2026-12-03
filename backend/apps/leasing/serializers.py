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
        g = lambda k, d=None: attrs.get(k, getattr(self.instance, k, d) if self.instance is not None else d)
        errs = {}
        if g("monthly_rent") is not None and g("monthly_rent") <= 0:
            errs["monthly_rent"] = "Rent must be greater than zero."
        for k, label in (("service_charge", "Service charge"), ("security_deposit", "Security deposit")):
            if g(k) is not None and g(k) < 0:
                errs[k] = f"{label} cannot be negative."
        if g("escalation_percent") is not None and not (0 <= g("escalation_percent") <= 100):
            errs["escalation_percent"] = "Escalation must be between 0 and 100 %."
        if g("escalation_months") is not None and g("escalation_months") > 120:
            errs["escalation_months"] = "Escalation interval is too long (max 120 months)."
        if g("grace_days") is not None and g("grace_days") > 365:
            errs["grace_days"] = "Grace days cannot be more than 365."
        sd, ed = g("start_date"), g("end_date")
        if g("rent_free_months") is not None and sd and ed and g("rent_free_months") * 30 > (ed - sd).days + 30:
            errs["rent_free_months"] = "Rent-free months cannot be longer than the lease."
        if errs:
            raise serializers.ValidationError(errs)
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
