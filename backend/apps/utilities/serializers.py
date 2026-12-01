from rest_framework import serializers

from apps.core.serializers_util import plain

from .models import Meter, MeterReading, ServiceChargePool, ServiceChargeShare, UtilityCharge

MeterSerializer = plain(Meter)
PoolSerializer = plain(ServiceChargePool, read_only=("status", "allocated_at"))


class ReadingSerializer(serializers.ModelSerializer):
    meter_code = serializers.CharField(source="meter.code", read_only=True)
    uom = serializers.CharField(source="meter.uom", read_only=True)

    class Meta:
        model = MeterReading
        fields = ["id", "meter", "meter_code", "uom", "date", "reading", "consumption", "note"]
        read_only_fields = ["consumption"]


class ChargeSerializer(serializers.ModelSerializer):
    tenant_name = serializers.SerializerMethodField()
    invoice_number = serializers.CharField(source="invoice.number", read_only=True, default=None)

    class Meta:
        model = UtilityCharge
        fields = ["id", "reading", "lease", "tenant_name", "amount", "description", "invoice", "invoice_number"]

    def get_tenant_name(self, c):
        return str(c.lease.tenant)


class ShareSerializer(serializers.ModelSerializer):
    tenant_name = serializers.SerializerMethodField()
    invoice_number = serializers.CharField(source="invoice.number", read_only=True, default=None)

    class Meta:
        model = ServiceChargeShare
        fields = ["id", "pool", "lease", "tenant_name", "amount", "invoice", "invoice_number"]

    def get_tenant_name(self, s):
        return str(s.lease.tenant)
