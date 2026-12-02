from rest_framework import serializers

from apps.core.serializers_util import plain

from .models import (SupplierAdvance, PurchaseReturn, ItemGroup, LandedCost, Warehouse, GoodsReceipt, POLine, PurchaseOrder, StockItem, StockMovement, Supplier, SupplierBill, SupplierPayment, WithholdingRemittance)

SupplierSerializer = plain(Supplier)
ItemGroupSerializer = plain(ItemGroup)
WarehouseSerializer = plain(Warehouse)
LandedCostSerializer = plain(LandedCost)


class StockItemSerializer(plain(StockItem, read_only=("qty_on_hand", "stock_value"))):
    avg_cost = serializers.DecimalField(max_digits=16, decimal_places=4, read_only=True)


class POLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = POLine
        fields = ["id", "item", "description", "qty", "unit_price", "received_qty"]


class POSerializer(serializers.ModelSerializer):
    lines = POLineSerializer(many=True, read_only=True)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    total = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)
    receipts = serializers.SerializerMethodField()

    def get_receipts(self, po):
        return [{"id": g.id, "number": g.number} for g in po.receipts.all()]

    class Meta:
        model = PurchaseOrder
        fields = ["id", "number", "supplier", "supplier_name", "date", "expected_date", "status", "property", "building", "warehouse", "project", "expense_key",
                  "memo", "received_value", "billed_value", "total", "created_by", "approved_by", "lines", "receipts"]
        read_only_fields = fields


class GRNSerializer(serializers.ModelSerializer):
    po_number = serializers.CharField(source="po.number", read_only=True)
    supplier_name = serializers.CharField(source="po.supplier.name", read_only=True)

    class Meta:
        model = GoodsReceipt
        fields = ["id", "number", "po", "po_number", "supplier_name", "date", "value"]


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

    class Meta:
        model = SupplierBill
        fields = ["id", "number", "supplier", "supplier_name", "supplier_ref", "po", "po_number", "date", "due_date", "amount", "input_vat",
                  "amount_paid", "balance", "status", "memo"]


class SupplierPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupplierPayment
        fields = ["id", "number", "bill", "date", "amount", "withholding", "method", "reference"]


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
