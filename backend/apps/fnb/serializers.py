from rest_framework import serializers

from apps.core.api import OrgModelSerializer
from apps.core.serializers_util import plain

from .models import (DiningTable, FnbOrder, FnbOrderLine, FnbPayment, LeaseFnbTerms, MenuCategory, MenuItem, OutletShift, Recipe, RecipeLine, SalesDeclaration)

TermsSerializer = plain(LeaseFnbTerms)
CategorySerializer = plain(MenuCategory)
TableSerializer = plain(DiningTable)
DeclarationSerializer = plain(SalesDeclaration, read_only=("rent_due", "fees_due", "status", "declared_by", "invoice", "period_start", "period_end", "gross_sales"))


_MenuBase = plain(MenuItem)


class MenuItemSerializer(_MenuBase):
    category_name = serializers.CharField(source="category.name", read_only=True, default="")
    has_recipe = serializers.SerializerMethodField()

    def get_has_recipe(self, o):
        return hasattr(o, "recipe")


class RecipeLineSerializer(serializers.ModelSerializer):
    stock_name = serializers.CharField(source="stock_item.name", read_only=True)
    uom = serializers.CharField(source="stock_item.uom", read_only=True)

    class Meta:
        model = RecipeLine
        fields = ["id", "stock_item", "stock_name", "uom", "qty"]


class LineSerializer(serializers.ModelSerializer):
    class Meta:
        model = FnbOrderLine
        fields = ["id", "item", "name", "qty", "price", "note", "station", "status", "sent_at"]


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = FnbPayment
        fields = ["id", "method", "amount", "reference"]


class OrderSerializer(serializers.ModelSerializer):
    lines = LineSerializer(many=True, read_only=True)
    payments = PaymentSerializer(many=True, read_only=True)
    table_code = serializers.CharField(source="table.code", read_only=True, default="")
    outlet_name = serializers.CharField(source="outlet.name", read_only=True)
    guest_name = serializers.SerializerMethodField()
    room = serializers.SerializerMethodField()

    class Meta:
        model = FnbOrder
        fields = ["id", "number", "outlet", "outlet_name", "kind", "table", "table_code", "reservation", "guest_name", "room", "source", "status", "guests", "note",
                  "opened_at", "paid_at", "subtotal", "service_charge", "discount", "total", "tip", "lines", "payments"]
        read_only_fields = fields

    def get_guest_name(self, o):
        return o.reservation.guest.full_name if o.reservation_id else ""

    def get_room(self, o):
        return str(o.reservation.room) if o.reservation_id and getattr(o.reservation, "room_id", None) else ""


class ShiftSerializer(serializers.ModelSerializer):
    opened_by_name = serializers.SerializerMethodField()

    class Meta:
        model = OutletShift
        fields = ["id", "outlet", "opened_by_name", "opened_at", "opening_float", "closed_at", "counted_cash", "expected_cash", "variance", "note"]

    def get_opened_by_name(self, o):
        return (o.opened_by.get_full_name() or o.opened_by.username) if o.opened_by_id else ""
