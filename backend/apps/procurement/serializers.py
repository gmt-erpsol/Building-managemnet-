from decimal import Decimal

from rest_framework import serializers

from apps.core.serializers_util import plain

from .models import (SupplierAdvance, PurchaseReturn, ItemGroup, LandedCost, Warehouse, GoodsReceipt, POLine, PurchaseOrder, StockItem, StockMovement, Supplier, SupplierBill, SupplierPayment, WithholdingRemittance)

SupplierSerializer = plain(Supplier)
ItemGroupSerializer = plain(ItemGroup)
WarehouseSerializer = plain(Warehouse)
LandedCostSerializer = plain(LandedCost)


class StockItemSerializer(plain(StockItem, read_only=("qty_on_hand", "stock_value"))):
    avg_cost = serializers.DecimalField(max_digits=16, decimal_places=4, read_only=True)


def po_items_summary(po):
    """What is being bought, in one line for a list: 'Cement ×50, Sand ×10 +2 more'."""
    ls = list(po.lines.all())

    def one(l):
        name = (l.item.name if l.item_id else "") or l.description
        q = int(l.qty) if l.qty == l.qty.to_integral() else format(l.qty.normalize(), "f")
        return f"{name} \u00d7{q}"
    return ", ".join(one(l) for l in ls[:3]) + (f" +{len(ls) - 3} more" if len(ls) > 3 else "")


class POLineSerializer(serializers.ModelSerializer):
    item_code = serializers.CharField(source="item.code", read_only=True, default="")
    item_name = serializers.CharField(source="item.name", read_only=True, default="")
    unit = serializers.SerializerMethodField()
    line_total = serializers.SerializerMethodField()

    def get_unit(self, l):
        return l.item.uom if l.item_id else ""

    def get_line_total(self, l):
        return str((l.qty * l.unit_price).quantize(Decimal("0.01")))

    class Meta:
        model = POLine
        fields = ["id", "item", "item_code", "item_name", "unit", "description", "qty", "unit_price", "line_total", "received_qty"]


class POSerializer(serializers.ModelSerializer):
    lines = POLineSerializer(many=True, read_only=True)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    total = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)
    receipts = serializers.SerializerMethodField()
    items_summary = serializers.SerializerMethodField()
    project_code = serializers.CharField(source="project.code", read_only=True, default="")
    bills = serializers.SerializerMethodField()

    def get_receipts(self, po):
        return [{"id": g.id, "number": g.number} for g in po.receipts.all()]

    def get_bills(self, po):
        return [{"id": b.id, "number": b.number, "supplier_ref": b.supplier_ref, "amount": str(b.amount), "status": b.status} for b in po.bills.all()]

    def get_items_summary(self, po):
        return po_items_summary(po)

    class Meta:
        model = PurchaseOrder
        fields = ["id", "number", "supplier", "supplier_name", "date", "expected_date", "status", "property", "building", "warehouse", "project", "expense_key",
                  "memo", "received_value", "billed_value", "total", "created_by", "approved_by", "lines", "receipts", "items_summary", "project_code", "bills"]
        read_only_fields = fields


class GRNSerializer(serializers.ModelSerializer):
    po_number = serializers.CharField(source="po.number", read_only=True)
    supplier_name = serializers.CharField(source="po.supplier.name", read_only=True)
    lines = serializers.SerializerMethodField()

    def get_lines(self, g):
        """The stock items booked in by this receipt (goods that are not stock items are charged straight to expense and have no stock line)."""
        from .models import StockMovement
        return [{"item_code": m.item.code, "item_name": m.item.name, "warehouse": m.warehouse.name if m.warehouse_id else "", "qty": str(m.qty), "value": str(m.value)}
                for m in StockMovement.objects.filter(organization=g.organization, kind="receipt", reference=g.number).select_related("item", "warehouse")]

    class Meta:
        model = GoodsReceipt
        fields = ["id", "number", "po", "po_number", "supplier_name", "date", "value", "lines"]


class MovementSerializer(serializers.ModelSerializer):
    item_code = serializers.CharField(source="item.code", read_only=True)
    item_name = serializers.CharField(source="item.name", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True, default="")

    class Meta:
        model = StockMovement
        fields = ["id", "item", "item_code", "item_name", "warehouse_name", "date", "kind", "qty", "value", "reference", "reason"]


class BillSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    balance = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)
    po_number = serializers.CharField(source="po.number", read_only=True, default=None)
    payments = serializers.SerializerMethodField()
    items_summary = serializers.SerializerMethodField()

    def get_payments(self, b):
        return [{"id": p.id, "number": p.number, "date": p.date, "amount": str(p.amount), "withholding": str(p.withholding), "method": p.method, "reference": p.reference, "voided": p.voided, "void_reason": p.void_reason}
                for p in b.payments.all()]

    def get_items_summary(self, b):
        """For a bill raised against an order: what the order buys."""
        return po_items_summary(b.po) if b.po_id else ""

    class Meta:
        model = SupplierBill
        fields = ["id", "number", "supplier", "supplier_name", "supplier_ref", "po", "po_number", "date", "due_date", "amount", "input_vat",
                  "amount_paid", "balance", "status", "memo", "payments", "items_summary"]


class SupplierPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupplierPayment
        fields = ["id", "number", "bill", "date", "amount", "withholding", "method", "reference", "voided", "void_reason"]


class RemittanceSerializer(serializers.ModelSerializer):
    class Meta:
        model = WithholdingRemittance
        fields = ["id", "number", "date", "amount", "method", "reference"]


class SupplierAdvanceSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    balance = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)

    class Meta:
        model = SupplierAdvance
        fields = ["id", "number", "supplier", "supplier_name", "date", "amount", "applied", "balance", "method", "reference"]


class PurchaseReturnSerializer(serializers.ModelSerializer):
    po_number = serializers.CharField(source="po.number", read_only=True)

    class Meta:
        model = PurchaseReturn
        fields = ["id", "number", "po", "po_number", "date", "value", "reason"]
