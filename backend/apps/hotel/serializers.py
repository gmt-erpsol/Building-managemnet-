from rest_framework import serializers

from apps.core.api import OrgModelSerializer

from . import services
from .models import FolioCharge, FolioPayment, Guest, HousekeepingTask, Hotel, Outlet, OutletSale, Reservation, Room, RoomType


def _plain(model, **meta):
    class S(OrgModelSerializer):
        class Meta:
            fields = "__all__"
            read_only_fields = ("organization",)
    S.Meta.model = model
    S.__name__ = f"{model.__name__}Serializer"
    return S


HotelSerializer = _plain(Hotel)
OutletSerializer = _plain(Outlet)
OutletSaleSerializer = _plain(OutletSale)
RoomTypeSerializer = _plain(RoomType)
GuestSerializer = _plain(Guest)


class RoomSerializer(OrgModelSerializer):
    type_name = serializers.CharField(source="room_type.name", read_only=True)
    floor_level = serializers.IntegerField(source="floor.level", read_only=True)
    display_status = serializers.SerializerMethodField()

    class Meta:
        model = Room
        fields = "__all__"
        read_only_fields = ("organization", "occupied")

    def get_display_status(self, r):
        return "occupied" if r.occupied else r.status


class ChargeSerializer(serializers.ModelSerializer):
    total = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = FolioCharge
        fields = ["id", "date", "kind", "description", "amount", "tax_amount", "total"]


class FolioPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = FolioPayment
        fields = ["id", "date", "kind", "method", "amount", "reference", "receipt_no"]


class ReservationSerializer(OrgModelSerializer):
    guest_name = serializers.CharField(source="guest.full_name", read_only=True)
    room_number = serializers.CharField(source="room.number", read_only=True, default=None)
    room_type_name = serializers.CharField(source="room_type.name", read_only=True)
    nights = serializers.IntegerField(read_only=True)
    balance_due = serializers.SerializerMethodField()
    guest_data = serializers.DictField(write_only=True, required=False)
    guest = serializers.PrimaryKeyRelatedField(queryset=Guest.objects.all(), required=False)
    rate = serializers.DecimalField(max_digits=12, decimal_places=2, required=False)

    class Meta:
        model = Reservation
        fields = ["id", "number", "hotel", "guest", "guest_data", "guest_name", "room_type", "room_type_name", "room",
                  "room_number", "check_in", "check_out", "nights", "adults", "children", "rate", "status", "source",
                  "company", "notes", "balance_due"]
        read_only_fields = ["number", "status"]

    def get_balance_due(self, r):
        return services.folio(r)["balance_due"]

    def create(self, v):
        req = self.context["request"]
        guest = v.get("guest")
        if guest is None:
            gd = v.pop("guest_data", None)
            if not gd or not gd.get("full_name"):
                raise serializers.ValidationError({"guest": "Choose a guest or enter the guest's name."})
            guest = Guest.objects.create(organization=req.user.organization,
                                         **{k: gd.get(k, "") for k in ("full_name", "phone", "email", "nationality", "id_type", "id_number")})
        return services.create_reservation(hotel=v["hotel"], guest=guest, room_type=v["room_type"], room=v.get("room"),
                                           check_in=v["check_in"], check_out=v["check_out"], rate=v.get("rate"),
                                           adults=v.get("adults", 1), children=v.get("children", 0),
                                           source=v.get("source", "direct"), company=v.get("company", ""),
                                           notes=v.get("notes", ""), user=req.user)

    def update(self, inst, v):
        if inst.status != Reservation.Status.RESERVED:
            raise serializers.ValidationError("Only reservations that have not checked in can be modified.")
        v.pop("guest_data", None)
        for k, val in v.items():
            setattr(inst, k, val)
        if services.type_availability(inst.hotel, inst.room_type, inst.check_in, inst.check_out, exclude_pk=inst.pk) < 1:
            raise serializers.ValidationError("No rooms available for the new dates/type.")
        inst.save()
        return inst


class HousekeepingSerializer(serializers.ModelSerializer):
    room_number = serializers.CharField(source="room.number", read_only=True)
    floor_level = serializers.IntegerField(source="room.floor.level", read_only=True)

    class Meta:
        model = HousekeepingTask
        fields = ["id", "room", "room_number", "floor_level", "date", "status", "notes", "completed_at"]
