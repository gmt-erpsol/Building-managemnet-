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
    contract_no = serializers.CharField(source="lease.contract_no", read_only=True, default="")
    original_number = serializers.CharField(source="original_invoice.number", read_only=True, default="")
    settlements = serializers.SerializerMethodField()
    summary = serializers.SerializerMethodField()

    def get_settlements(self, i):
        """What has been applied to this invoice: receipts, advances/deposits and credit notes."""
        out = []
        for a in i.allocations.all():                      # prefetched by the viewset (no query per invoice)
            if a.payment_id:
                out.append({"type": "payment", "number": a.payment.number, "date": a.date or a.payment.date, "amount": str(a.amount), "note": a.payment.get_purpose_display()})
            elif a.credit_note_id:
                out.append({"type": "credit_note", "number": a.credit_note.number, "date": a.date or a.credit_note.issue_date, "amount": str(a.amount), "note": a.credit_note.memo})
            else:
                out.append({"type": "other", "number": "", "date": a.date, "amount": str(a.amount), "note": ""})
        return out

    def get_summary(self, i):
        """What the invoice is for, in one line for the list: 'Rent, Service charge'."""
        ds = [l.description for l in i.lines.all()]
        return ", ".join(ds[:2]) + (f" +{len(ds) - 2} more" if len(ds) > 2 else "")

    class Meta:
        model = Invoice
        fields = ["id", "number", "kind", "tenant", "tenant_name", "lease", "contract_no", "original_invoice", "original_number", "issue_date", "due_date",
                  "subtotal", "tax_amount", "total", "amount_paid", "balance", "status", "void_reason", "memo", "lines", "settlements", "summary"]

    def get_tenant_name(self, i):
        return str(i.tenant)


class PaymentSerializer(serializers.ModelSerializer):
    tenant_name = serializers.SerializerMethodField()
    unallocated = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)
    contract_no = serializers.CharField(source="lease.contract_no", read_only=True, default="")
    applied_to = serializers.SerializerMethodField()

    def get_applied_to(self, p):
        return [{"invoice": a.invoice.number, "amount": str(a.amount), "date": a.date or p.date} for a in p.allocations.all()]

    class Meta:
        model = Payment
        fields = ["id", "number", "tenant", "tenant_name", "lease", "contract_no", "date", "amount", "withheld", "method", "reference", "purpose",
                  "allocated", "unallocated", "memo", "applied_to", "voided", "void_reason"]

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
