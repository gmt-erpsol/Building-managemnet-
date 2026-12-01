from rest_framework import serializers

from apps.core.api import OrgModelSerializer

from apps.core.serializers_util import plain

from .models import Invoice, InvoiceLine, Payment, Penalty, PenaltyPolicy


class InvoiceLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceLine
        fields = ["id", "description", "amount", "tax_percent", "tax_amount", "account_key"]


class InvoiceSerializer(serializers.ModelSerializer):
    lines = InvoiceLineSerializer(many=True, read_only=True)
    tenant_name = serializers.SerializerMethodField()
    balance = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)

    class Meta:
        model = Invoice
        fields = ["id", "number", "kind", "tenant", "tenant_name", "lease", "original_invoice", "issue_date", "due_date",
                  "subtotal", "tax_amount", "total", "amount_paid", "balance", "status", "memo", "lines"]

    def get_tenant_name(self, i):
        return str(i.tenant)


class PaymentSerializer(serializers.ModelSerializer):
    tenant_name = serializers.SerializerMethodField()
    unallocated = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)

    class Meta:
        model = Payment
        fields = ["id", "number", "tenant", "tenant_name", "lease", "date", "amount", "withheld", "method", "reference", "purpose",
                  "allocated", "unallocated", "memo"]

    def get_tenant_name(self, p):
        return str(p.tenant)


PenaltyPolicySerializer = plain(PenaltyPolicy)


class PenaltySerializer(serializers.ModelSerializer):
    invoice_number = serializers.CharField(source="invoice.number", read_only=True)
    tenant_name = serializers.SerializerMethodField()
    penalty_invoice_number = serializers.CharField(source="penalty_invoice.number", read_only=True)

    class Meta:
        model = Penalty
        fields = ["id", "invoice", "invoice_number", "tenant_name", "period_index", "amount", "tax_amount", "penalty_invoice",
                  "penalty_invoice_number", "waived", "waive_reason"]

    def get_tenant_name(self, p):
        return str(p.invoice.tenant)
