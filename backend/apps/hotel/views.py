from datetime import date

from django.db.models import Count
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api import OrgScopedViewSet
from apps.core.exceptions import DomainError
from apps.core.models import Role
from apps.core.permissions import ModuleLicensed, OrgRolePermission

from . import services
from . import serializers as s
from .models import Guest, Hotel, HousekeepingTask, Outlet, Reservation, Room, RoomType

MGR = (Role.HOTEL_MANAGER,)
FRONT = (Role.HOTEL_MANAGER, Role.RECEPTIONIST, Role.RESERVATION_OFFICER)
HK = (Role.HOTEL_MANAGER, Role.HOUSEKEEPING_SUPERVISOR, Role.HOUSEKEEPING_STAFF)
CASHIERS = FRONT + (Role.CASHIER, Role.ACCOUNTANT, Role.FINANCE_MANAGER)


def _d(v, default=None):
    return date.fromisoformat(v) if v else default


class _Hotel(OrgScopedViewSet):
    module_key = "hotel"


class HotelViewSet(_Hotel):
    queryset = Hotel.objects.all()
    serializer_class = s.HotelSerializer
    write_roles = MGR


class OutletViewSet(_Hotel):
    """Cafes, restaurants and other service outlets of the company, each in a building (and floor)."""
    queryset = Outlet.objects.select_related("building", "floor")
    serializer_class = s.OutletSerializer
    write_roles = MGR
    action_roles = {"sale": CASHIERS, "sales": FRONT + (Role.CASHIER, Role.ACCOUNTANT, Role.FINANCE_MANAGER)}
    filterset_fields = ["kind", "building", "floor", "is_active"]

    @action(detail=True, methods=["get", "post"])
    def sale(self, request, pk=None):
        o = self.get_object()
        if request.method == "GET":
            return Response(s.OutletSaleSerializer(o.sales.all()[:200], many=True).data)
        d = request.data
        sale = services.record_outlet_sale(o, d.get("amount", 0), d.get("method", "cash"), _d(d.get("date"), date.today()), d.get("description", ""),
                                           request.user, vat=bool(d.get("vat", True)))
        return Response(s.OutletSaleSerializer(sale).data, status=201)


class RoomTypeViewSet(_Hotel):
    queryset = RoomType.objects.all()
    serializer_class = s.RoomTypeSerializer
    write_roles = MGR
    filterset_fields = ["hotel"]


class RoomViewSet(_Hotel):
    queryset = Room.objects.select_related("room_type", "floor")
    serializer_class = s.RoomSerializer
    write_roles = MGR + (Role.HOUSEKEEPING_SUPERVISOR,)
    filterset_fields = ["hotel", "status", "room_type", "floor"]
    search_fields = ["number"]

    @action(detail=False, methods=["get"], url_path="free")
    def free(self, request):
        """Rooms that can be given to a stay: ?hotel=&room_type=&check_in=&check_out=&include=<room id kept in the list>.
        For a check-in the room must also be clean and ready (ready=1)."""
        try:
            ci, co = date.fromisoformat(request.query_params.get("check_in", "")), date.fromisoformat(request.query_params.get("check_out", ""))
        except ValueError:
            raise DomainError("Enter check-in and check-out dates.")
        hotel = Hotel.objects.filter(organization=request.user.organization, pk=request.query_params.get("hotel")).first()
        if hotel is None:
            raise DomainError("Unknown hotel.")
        rt = request.query_params.get("room_type")
        qs = services.rooms_free(hotel, ci, co, int(rt) if rt and rt.isdigit() else None).select_related("floor", "room_type")
        if request.query_params.get("ready") == "1":
            qs = qs.filter(occupied=False, status__in=Room.READY)
        return Response([{"id": r.id, "number": r.number, "floor_level": r.floor.level, "room_type": r.room_type_id, "room_type_name": r.room_type.name,
                          "status": r.status} for r in qs.order_by("number")])

    @action(detail=False, methods=["get"])
    def map(self, request):
        """Rooms grouped by floor for the visual room map."""
        hotel = request.query_params.get("hotel")
        qs = self.get_queryset().filter(hotel_id=hotel) if hotel else self.get_queryset()
        floors = {}
        for r in qs.order_by("-floor__level", "number"):
            f = floors.setdefault(r.floor_id, {"floor_id": r.floor_id, "level": r.floor.level, "name": r.floor.name, "rooms": []})
            f["rooms"].append({"id": r.id, "number": r.number, "type": r.room_type.name, "status": r.status,
                               "occupied": r.occupied, "display_status": "occupied" if r.occupied else r.status})
        return Response(list(floors.values()))

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        """Occupancy history of one room for a date window: who stayed, when, and their folio; plus a day-by-day status strip."""
        from datetime import timedelta
        room = self.get_object()
        today = date.today()
        try:
            start = date.fromisoformat(request.query_params.get("start") or str(today - timedelta(days=60)))
            end = date.fromisoformat(request.query_params.get("end") or str(today + timedelta(days=30)))
        except ValueError:
            raise DomainError("Dates must look like 2026-01-31.")
        if end < start:
            raise DomainError("The end date is before the start date.")
        if (end - start).days > 366:
            raise DomainError("Choose a window of at most one year.")
        res = (Reservation.objects.filter(room=room, check_in__lte=end, check_out__gt=start)
               .exclude(status__in=["cancelled"]).select_related("guest").prefetch_related("charges", "payments", "discounts").order_by("-check_in"))
        stays = []
        for r in res:
            f = services.folio(r)
            stays.append({
                "id": r.id, "number": r.number, "status": r.status, "source": r.source, "company": r.company,
                "check_in": r.check_in, "check_out": r.check_out, "nights": r.nights, "rate": r.rate,
                "actual_check_in": r.actual_check_in, "actual_check_out": r.actual_check_out, "adults": r.adults, "children": r.children,
                "guest": {"id": r.guest_id, "name": r.guest.full_name, "phone": r.guest.phone, "email": r.guest.email,
                          "nationality": getattr(r.guest, "nationality", ""), "id_type": getattr(r.guest, "id_type", ""), "id_number": getattr(r.guest, "id_number", "")},
                "folio": {k: v for k, v in f.items()},
                "charges": [{"date": c.date, "kind": c.kind, "description": c.description, "amount": c.amount, "tax": c.tax_amount} for c in r.charges.all()],
                "payments": [{"date": p.date, "kind": p.kind, "method": p.method, "amount": p.amount, "receipt_no": p.receipt_no} for p in r.payments.all()],
            })
        # day by day: occupied (checked in / out), reserved (still to arrive), otherwise vacant
        days, d = [], start
        while d <= end:
            state, who = "vacant", ""
            for r in res:
                if r.check_in <= d < r.check_out:
                    state = "reserved" if r.status in ("reserved", "no_show") else "occupied"
                    who = r.guest.full_name
                    break
            days.append({"date": d, "state": state, "guest": who})
            d += timedelta(days=1)
        tasks = [{"date": t.date, "status": t.status, "notes": t.notes, "completed_at": t.completed_at}
                 for t in HousekeepingTask.objects.filter(room=room, date__gte=start, date__lte=end).order_by("-date")[:200]]
        return Response({"room": {"id": room.id, "number": room.number, "type": room.room_type.name, "status": room.status, "occupied": room.occupied},
                         "start": start, "end": end, "stays": stays, "days": days, "housekeeping": tasks,
                         "summary": {"stays": len(stays), "nights_occupied": sum(1 for x in days if x["state"] == "occupied"),
                                     "nights_reserved": sum(1 for x in days if x["state"] == "reserved"), "days": len(days)}})


class GuestViewSet(_Hotel):
    queryset = Guest.objects.all()
    serializer_class = s.GuestSerializer
    write_roles = FRONT
    search_fields = ["full_name", "phone", "email", "id_number"]


class ReservationViewSet(_Hotel):
    queryset = Reservation.objects.select_related("guest", "room", "room_type", "hotel").prefetch_related("charges", "payments", "discounts")
    serializer_class = s.ReservationSerializer
    write_roles = FRONT
    action_roles = {"payment": CASHIERS, "charge": FRONT, "check_in": FRONT, "check_out": CASHIERS,
                    "cancel": FRONT, "transfer": FRONT, "extend": FRONT, "discount": MGR}
    filterset_fields = ["hotel", "status", "source", "guest"]
    search_fields = ["number", "guest__full_name", "guest__phone", "room__number"]

    def destroy(self, request, *a, **k):
        raise DomainError("Reservations are never deleted; cancel them instead.")

    @action(detail=True, methods=["post"], url_path="check-in")
    def check_in(self, request, pk=None):
        room = None
        if request.data.get("room"):
            room = Room.objects.filter(organization=request.user.organization, pk=request.data["room"]).first()
            if room is None:
                raise DomainError("Unknown room.")
        r = services.check_in(self.get_object(), room, request.user, _d(request.data.get("date")))
        data = s.ReservationSerializer(r, context={"request": request}).data
        from apps.core.settings_store import get_setting
        if get_setting(request.user.organization, "portals.guest_login_on_check_in"):
            try:                                   # a portal problem must never stop a check-in
                from apps.portals import services as portal
                a = portal.issue_stay_login(r, request.user)
                data = {**data, "portal_login": portal.slip(a, a.stay_password)}
            except Exception:
                import logging
                logging.getLogger(__name__).exception("guest portal login could not be made for %s", r.number)
        return Response(data)

    @action(detail=True, methods=["post"], url_path="check-out")
    def check_out(self, request, pk=None):
        r = services.check_out(self.get_object(), request.user, _d(request.data.get("date")))
        return Response(s.ReservationSerializer(r, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        r = services.cancel_reservation(self.get_object(), request.user, no_show=bool(request.data.get("no_show")), deposit=request.data.get("deposit"), method=request.data.get("method", "cash"))
        return Response(s.ReservationSerializer(r, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def extend(self, request, pk=None):
        try:
            out = date.fromisoformat(str(request.data.get("check_out") or ""))
        except ValueError:
            raise DomainError("Enter the new check-out date.")
        r = services.extend_stay(self.get_object(), out, request.user)
        return Response(s.ReservationSerializer(r, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def transfer(self, request, pk=None):
        room = Room.objects.filter(organization=request.user.organization, pk=request.data.get("room")).first()
        if room is None:
            raise DomainError("Unknown room.")
        r = services.transfer_room(self.get_object(), room, request.user)
        return Response(s.ReservationSerializer(r, context={"request": request}).data)

    @action(detail=True, methods=["get", "post"])
    def charge(self, request, pk=None):
        res = self.get_object()
        if request.method == "POST":
            services.add_charge(res, request.data.get("kind", "other"), request.data.get("description", "Charge"),
                                request.data.get("amount", 0), _d(request.data.get("date"), date.today()), request.user)
        return self.folio(request, pk)

    @action(detail=True, methods=["post"])
    def discount(self, request, pk=None):
        from apps.core.approvals import gate
        res = self.get_object()
        blocked = gate(request, "hotel.discount", f"res:{res.pk}", request.data.get("amount", 0), f"Hotel discount on reservation {res.pk}")
        if blocked:
            return blocked
        services.give_discount(res, request.data.get("amount", 0), request.data.get("reason", ""), _d(request.data.get("date"), date.today()), request.user)
        return self.folio(request, pk)

    @action(detail=True, methods=["post"])
    def payment(self, request, pk=None):
        res = self.get_object()
        services.take_payment(res, request.data.get("amount", 0), request.data.get("method", "cash"),
                              _d(request.data.get("date"), date.today()), request.data.get("kind", "payment"),
                              request.data.get("reference", ""), request.user)
        return self.folio(request, pk)

    @action(detail=True, methods=["get"])
    def folio(self, request, pk=None):
        res = self.get_object()
        return Response({"reservation": s.ReservationSerializer(res, context={"request": request}).data,
                         "charges": s.ChargeSerializer(res.charges.all(), many=True).data,
                         "payments": s.FolioPaymentSerializer(res.payments.all(), many=True).data,
                         **services.folio(res)})


class HousekeepingViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    queryset = HousekeepingTask.objects.select_related("room__floor")
    serializer_class = s.HousekeepingSerializer
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "hotel"
    write_roles = HK
    filterset_fields = ["status", "room"]

    def get_queryset(self):
        qs = super().get_queryset()
        oid = self.request.user.organization_id
        return qs.filter(organization_id=oid) if oid else qs.none()

    def list(self, request, *a, **k):
        if request.user.organization_id:                               # rooms found dirty without a task get one; clean rooms close their open task
            services.sync_housekeeping(request.user.organization, request.user)
        return super().list(request, *a, **k)

    def perform_create(self, ser):
        ser.save(organization=self.request.user.organization)

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        return Response(s.HousekeepingSerializer(services.start_cleaning(self.get_object(), request.user)).data)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        return Response(s.HousekeepingSerializer(services.complete_cleaning(self.get_object(), request.user)).data)


class _Rep(APIView):
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "hotel"

    def hotel(self, request, key="hotel"):
        h = Hotel.objects.filter(organization=request.user.organization, pk=request.query_params.get(key) or request.data.get(key)).first()
        if h is None:
            raise DomainError("Choose a hotel.")
        return h


class NightAuditView(_Rep):
    write_roles = MGR + (Role.ACCOUNTANT, Role.FINANCE_MANAGER)

    def post(self, request):
        return Response(services.night_audit(self.hotel(request), _d(request.data.get("date"), date.today()), request.user), status=201)


class AvailabilityView(_Rep):
    def get(self, request):
        h = self.hotel(request)
        ci, co = _d(request.query_params.get("check_in")), _d(request.query_params.get("check_out"))
        if not ci or not co or co <= ci:
            raise DomainError("Provide valid check_in and check_out dates.")
        out = []
        for rt in RoomType.objects.filter(hotel=h):
            out.append({"room_type": rt.id, "name": rt.name, "rate": rt.base_rate,
                        "available": max(services.type_availability(h, rt, ci, co), 0)})
        return Response(out)


class StatsView(_Rep):
    def get(self, request):
        today = date.today()
        return Response(services.stats(self.hotel(request), _d(request.query_params.get("start"), today.replace(day=1)),
                                       _d(request.query_params.get("end"), today)))


class FrontDeskView(_Rep):
    def get(self, request):
        fd = services.frontdesk(self.hotel(request), _d(request.query_params.get("date"), date.today()))
        ctx = {"request": request}
        ser = lambda qs: s.ReservationSerializer(qs, many=True, context=ctx).data
        return Response({"date": fd["date"], "arrivals": ser(fd["arrivals"]), "departures": ser(fd["departures"]),
                         "in_house": ser(fd["in_house"])})
