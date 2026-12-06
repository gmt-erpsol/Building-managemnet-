from datetime import date, timedelta

from django.db.models import Sum
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from rest_framework.response import Response

from apps.core.api import OrgScopedViewSet
from apps.core.exceptions import DomainError
from apps.core.models import Role
from apps.core.users_admin import IsCompanyAdmin
from apps.hotel.models import Outlet, Reservation

from . import services
from . import serializers as s
from .models import (DiningTable, FnbOrder, FnbOrderLine, LeaseFnbTerms, MenuCategory, MenuItem, OutletShift, Recipe, RecipeLine, SalesDeclaration)

MGR = (Role.HOTEL_MANAGER, Role.MALL_MANAGER)
SERVE = MGR + (Role.RECEPTIONIST, Role.CASHIER, Role.RESERVATION_OFFICER)
FIN = (Role.ACCOUNTANT, Role.FINANCE_MANAGER)
KITCHEN = SERVE + (Role.HOUSEKEEPING_SUPERVISOR,)


def _d(v, default=None):
    return date.fromisoformat(v) if v else default


class _F(OrgScopedViewSet):
    module_key = "hotel"
    write_roles = MGR


class _ByOutlet(_F):
    def get_queryset(self):
        qs = super().get_queryset()
        o = self.request.query_params.get("outlet")
        return qs.filter(outlet_id=o) if o else qs


class TermsViewSet(_ByOutlet):
    queryset = LeaseFnbTerms.objects.select_related("outlet")
    serializer_class = s.TermsSerializer
    write_roles = MGR + (Role.PROPERTY_MANAGER, Role.LEASING_OFFICER)

    @action(detail=False, methods=["get"])
    def alerts(self, request):
        return Response(services.licence_alerts(request.user.organization, int(request.query_params.get("days", 30))))

    @action(detail=True, methods=["post"])
    def preview(self, request, pk=None):
        t = self.get_object()
        a, b = _d(request.data.get("start")), _d(request.data.get("end"))
        if not (a and b):
            raise DomainError("Give the start and end dates.")
        rent, fees = services.calc_rent(t, request.data.get("gross", 0), a, b)
        return Response({"rent_due": rent, "fees_due": fees})


class DeclarationViewSet(_ByOutlet):
    queryset = SalesDeclaration.objects.select_related("outlet")
    serializer_class = s.DeclarationSerializer
    write_roles = MGR + FIN + (Role.PROPERTY_MANAGER, Role.LEASING_OFFICER)
    http_method_names = ["get", "post", "head", "options"]
    action_roles = {"accept": write_roles, "dispute": write_roles, "invoice": write_roles}

    def create(self, request, *a, **k):
        d = request.data
        o = Outlet.objects.filter(organization=request.user.organization, pk=d.get("outlet")).first()
        if o is None:
            raise DomainError("Choose the outlet.")
        x = services.declare_sales(o, _d(d.get("period_start")), _d(d.get("period_end")), d.get("gross_sales", 0), request.user, d.get("note", ""))
        return Response(s.DeclarationSerializer(x).data, status=201)

    @action(detail=True, methods=["post"])
    def accept(self, request, pk=None):
        x = self.get_object()
        x.status = "accepted"
        x.save(update_fields=["status"])
        return Response(s.DeclarationSerializer(x).data)

    @action(detail=True, methods=["post"])
    def invoice(self, request, pk=None):
        inv = services.invoice_declaration(self.get_object(), request.user, _d(request.data.get("date")))
        return Response({**s.DeclarationSerializer(self.get_object()).data, "invoice_number": inv.number}, status=201)

    @action(detail=True, methods=["post"])
    def dispute(self, request, pk=None):
        x = self.get_object()
        x.status = "disputed"
        x.note = (x.note + " | " + (request.data.get("note") or "disputed"))[:300]
        x.save(update_fields=["status", "note"])
        return Response(s.DeclarationSerializer(x).data)


class CategoryViewSet(_ByOutlet):
    queryset = MenuCategory.objects.all()
    serializer_class = s.CategorySerializer


class MenuItemViewSet(_ByOutlet):
    queryset = MenuItem.objects.select_related("category", "recipe")
    serializer_class = s.MenuItemSerializer
    action_roles = {"recipe": MGR}

    @action(detail=True, methods=["get", "put"])
    def recipe(self, request, pk=None):
        it = self.get_object()
        rec = Recipe.objects.filter(item=it).first()
        if request.method == "GET":
            return Response({"portions": rec.portions if rec else 1, "lines": s.RecipeLineSerializer(rec.lines.all(), many=True).data if rec else []})
        from apps.procurement.models import StockItem
        org = request.user.organization
        rec = rec or Recipe.objects.create(organization=org, item=it)
        rec.portions = request.data.get("portions") or 1
        rec.save()
        rec.lines.all().delete()
        for l in request.data.get("lines") or []:
            st = StockItem.objects.filter(organization=org, pk=l.get("stock_item")).first()
            if st is None or float(l.get("qty") or 0) <= 0:
                raise DomainError("Every recipe line needs a stock item and a quantity.")
            RecipeLine.objects.create(organization=org, recipe=rec, stock_item=st, qty=l["qty"])
        return Response({"portions": rec.portions, "lines": s.RecipeLineSerializer(rec.lines.all(), many=True).data})


class TableViewSet(_ByOutlet):
    queryset = DiningTable.objects.all()
    serializer_class = s.TableSerializer


class ShiftViewSet(_ByOutlet):
    queryset = OutletShift.objects.select_related("opened_by")
    serializer_class = s.ShiftSerializer
    write_roles = SERVE + FIN
    http_method_names = ["get", "post", "head", "options"]

    def create(self, request, *a, **k):
        o = Outlet.objects.filter(organization=request.user.organization, pk=request.data.get("outlet")).first()
        if o is None:
            raise DomainError("Choose the outlet.")
        return Response(s.ShiftSerializer(services.open_shift(o, request.user, request.data.get("opening_float", 0))).data, status=201)

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        sh = services.close_shift(self.get_object(), request.data.get("counted_cash", 0), request.data.get("note", ""), request.user)
        return Response({**s.ShiftSerializer(sh).data, **services.shift_summary(sh)})

    @action(detail=True, methods=["get"])
    def summary(self, request, pk=None):
        sh = self.get_object()
        return Response({**s.ShiftSerializer(sh).data, **services.shift_summary(sh)})

    @action(detail=False, methods=["get"])
    def current(self, request):
        o = Outlet.objects.filter(organization=request.user.organization, pk=request.query_params.get("outlet")).first()
        sh = services.current_shift(o) if o else None
        return Response({**s.ShiftSerializer(sh).data, **services.shift_summary(sh)} if sh else None)


class OrderViewSet(_ByOutlet):
    queryset = FnbOrder.objects.select_related("outlet", "table", "reservation__guest", "reservation__room").prefetch_related("lines", "payments")
    serializer_class = s.OrderSerializer
    write_roles = SERVE
    action_roles = {"line_status": KITCHEN, "kitchen": KITCHEN, "receipt": SERVE + FIN, "sync": SERVE}
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        qs = super().get_queryset()
        st = self.request.query_params.get("status")
        return qs.filter(status=st) if st else qs

    def _out(self, o, code=200, extra=None):
        o = self.get_queryset().get(pk=o.pk)
        return Response({**s.OrderSerializer(o).data, **(extra or {})}, status=code)

    def create(self, request, *a, **k):
        d = request.data
        org = request.user.organization
        o = Outlet.objects.filter(organization=org, pk=d.get("outlet")).first()
        if o is None:
            raise DomainError("Choose the outlet.")
        t = DiningTable.objects.filter(organization=org, pk=d.get("table")).first() if d.get("table") else None
        r = Reservation.objects.filter(organization=org, pk=d.get("reservation")).first() if d.get("reservation") else None
        order = services.open_order(o, request.user, d.get("kind", "dine_in"), t, r, d.get("guests", 1), d.get("note", ""))
        for l in d.get("lines") or []:
            self._add(order, l)
        return self._out(order, 201)

    def _add(self, order, l):
        it = MenuItem.objects.filter(organization=order.organization, pk=l.get("item")).first()
        if it is None:
            raise DomainError("Unknown menu item.")
        services.add_line(order, it, l.get("qty", 1), l.get("note", ""))

    @action(detail=True, methods=["post"])
    def add(self, request, pk=None):
        o = self.get_object()
        for l in (request.data.get("lines") or [request.data]):
            self._add(o, l)
        return self._out(o)

    @action(detail=True, methods=["post"])
    def send(self, request, pk=None):
        o = self.get_object()
        services.send_to_kitchen(o)
        return self._out(o)

    @action(detail=True, methods=["post"], url_path="void-line")
    def void_line(self, request, pk=None):
        o = self.get_object()
        line = o.lines.filter(pk=request.data.get("line")).first()
        if line is None:
            raise DomainError("Line not found.")
        services.void_line(line, request.data.get("reason", ""), request.user)
        return self._out(o)

    @action(detail=True, methods=["post"])
    def discount(self, request, pk=None):
        o = self.get_object()
        services.set_discount(o, request.data.get("amount", 0), request.data.get("reason", ""), request.user)
        return self._out(o)

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        o = self.get_object()
        o = services.pay(o, request.data.get("tenders") or [], request.user, request.data.get("tip", 0), _d(request.data.get("date")), request.data.get("fiscal_ref", ""))
        return self._out(o, 200, {"stock_short": getattr(o, "stock_short", [])})

    @action(detail=True, methods=["post"])
    def void(self, request, pk=None):
        o = self.get_object()
        services.void_order(o, request.data.get("reason", ""), request.user)
        return self._out(o)

    @action(detail=True, methods=["post"], url_path="line-status")
    def line_status(self, request, pk=None):
        o = self.get_object()
        line = o.lines.filter(pk=request.data.get("line")).first()
        if line is None:
            raise DomainError("Line not found.")
        services.set_line_status(line, request.data.get("status"))
        return self._out(o)

    @action(detail=True, methods=["post"])
    def receipt(self, request, pk=None):
        return Response(services.receipt(self.get_object(), request.user))

    @action(detail=False, methods=["post"])
    def sync(self, request):
        o = Outlet.objects.filter(organization=request.user.organization, pk=request.data.get("outlet")).first()
        if o is None:
            raise DomainError("Choose the outlet.")
        return Response(services.sync_offline(o, request.user, request.data.get("orders") or []))

    @action(detail=False, methods=["get"])
    def kitchen(self, request):
        """Lines waiting to be made, grouped by order, oldest first (the kitchen / bar screen)."""
        station = request.query_params.get("station")
        out = []
        qs = FnbOrder.objects.filter(organization=request.user.organization, status="open", lines__status__in=("sent", "preparing", "ready")).distinct().select_related("table", "outlet")
        if request.query_params.get("outlet"):
            qs = qs.filter(outlet_id=request.query_params["outlet"])
        for o in qs.order_by("id"):
            ls = [l for l in o.lines.all() if l.status in ("sent", "preparing", "ready") and (not station or l.station == station)]
            if ls:
                out.append({"id": o.pk, "number": o.number, "kind": o.kind, "table": o.table.code if o.table_id else "", "outlet": o.outlet.name, "source": o.source,
                            "lines": s.LineSerializer(ls, many=True).data, "since": min(l.sent_at for l in ls if l.sent_at) if any(l.sent_at for l in ls) else o.opened_at})
        return Response(out)

    @action(detail=False, methods=["get"])
    def report(self, request):
        o = Outlet.objects.filter(organization=request.user.organization, pk=request.query_params.get("outlet")).first()
        if o is None:
            raise DomainError("Choose the outlet.")
        end = _d(request.query_params.get("to"), date.today())
        start = _d(request.query_params.get("from"), end - timedelta(days=29))
        return Response(services.report(o, start, end))


class SampleDataView(APIView):
    """Demo companies only: load (or rebuild) the sample cafes, restaurant, menus, sales and requests so every screen has something to show."""
    permission_classes = [IsAuthenticated, IsCompanyAdmin]

    def get(self, request):
        org = request.user.organization
        loaded = FnbOrder.objects.filter(organization=org, outlet__code="DCAFE", status="paid").exists()
        return Response({"is_demo": bool(org.is_demo), "loaded": loaded})

    def post(self, request):
        from io import StringIO
        from apps.core.management.commands.seed_demo_fnb import Command
        org = request.user.organization
        if not org.is_demo:
            raise DomainError("Sample data can only be loaded into a demo company.")
        out = StringIO()
        Command(stdout=out).handle(org=org, actor=request.user, redo=True)
        return Response({"ok": True, "log": out.getvalue()[-1500:]})
