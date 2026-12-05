from datetime import date

from django.http import HttpResponse

from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api import OrgScopedViewSet
from apps.core.exceptions import DomainError
from apps.core.models import Role
from apps.core.permissions import ModuleLicensed, OrgRolePermission

from . import serializers as s
from . import bulk, services
from .models import Meter, MeterBill, MeterReading, ServiceChargePool, ServiceChargeShare, UtilityCharge

TECH = (Role.PROPERTY_MANAGER, Role.MALL_MANAGER, Role.MAINTENANCE_MANAGER, Role.MAINTENANCE_TECHNICIAN)
FIN = (Role.ACCOUNTANT, Role.FINANCE_MANAGER)


class _Base:
    module_key = "utilities"


class MeterViewSet(_Base, OrgScopedViewSet):
    queryset = Meter.objects.select_related("property", "unit")
    serializer_class = s.MeterSerializer
    write_roles = TECH
    filterset_fields = ["property", "kind", "unit"]
    search_fields = ["code"]


class ReadingViewSet(_Base, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    queryset = MeterReading.objects.select_related("meter")
    serializer_class = s.ReadingSerializer
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    write_roles = TECH
    filterset_fields = ["meter"]

    def get_queryset(self):
        oid = self.request.user.organization_id
        return super().get_queryset().filter(organization_id=oid) if oid else MeterReading.objects.none()

    def create(self, request, *a, **k):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        meter = ser.validated_data["meter"]
        if meter.organization_id != request.user.organization_id:
            raise DomainError("Invalid meter.")
        r = services.record_reading(meter, ser.validated_data["date"], ser.validated_data["reading"], request.user,
                                    ser.validated_data.get("note", ""))
        return Response(self.get_serializer(r).data, status=201)


class BillViewSet(_Base, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """The exact utility-office amount charged to a tenant for a meter and period (the alternative to readings)."""
    queryset = MeterBill.objects.select_related("meter__unit", "charge__lease__tenant", "charge__invoice")
    serializer_class = s.BillSerializer
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    write_roles = TECH + FIN
    filterset_fields = ["meter"]

    def get_queryset(self):
        oid = self.request.user.organization_id
        return super().get_queryset().filter(organization_id=oid) if oid else MeterBill.objects.none()

    def create(self, request, *a, **k):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        if v["meter"].organization_id != request.user.organization_id:
            raise DomainError("Invalid meter.")
        b = services.record_bill(v["meter"], v["period_start"], v["period_end"], v["amount"], request.user, v.get("reference", ""), v.get("note", ""))
        return Response(self.get_serializer(MeterBill.objects.get(pk=b.pk)).data, status=201)

    def perform_destroy(self, instance):
        services.delete_bill(instance, self.request.user)


class ChargeViewSet(_Base, mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = UtilityCharge.objects.select_related("lease__tenant", "invoice")
    serializer_class = s.ChargeSerializer
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    filterset_fields = ["lease"]

    def get_queryset(self):
        oid = self.request.user.organization_id
        qs = super().get_queryset().filter(organization_id=oid) if oid else UtilityCharge.objects.none()
        if self.request.query_params.get("unbilled"):
            qs = qs.filter(invoice__isnull=True)
        return qs


class PoolViewSet(_Base, OrgScopedViewSet):
    queryset = ServiceChargePool.objects.select_related("property").prefetch_related("shares__lease__tenant")
    serializer_class = s.PoolSerializer
    write_roles = FIN + (Role.PROPERTY_MANAGER, Role.MALL_MANAGER)
    filterset_fields = ["property", "status"]

    def update(self, request, *a, **k):
        if self.get_object().status != "draft":
            raise DomainError("An allocated pool cannot be edited.")
        return super().update(request, *a, **k)

    def destroy(self, request, *a, **k):
        if self.get_object().status != "draft":
            raise DomainError("An allocated pool cannot be deleted.")
        return super().destroy(request, *a, **k)

    @action(detail=True, methods=["post"])
    def allocate(self, request, pk=None):
        return Response(self.get_serializer(services.allocate_pool(self.get_object(), request.user)).data)

    @action(detail=True, methods=["get"])
    def shares(self, request, pk=None):
        return Response(s.ShareSerializer(self.get_object().shares.select_related("lease__tenant", "invoice"), many=True).data)


class BillRecoveriesView(APIView):
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "utilities"
    write_roles = FIN

    def post(self, request):
        as_of = date.fromisoformat(request.data["as_of"]) if request.data.get("as_of") else date.today()
        invs = services.bill_recoveries(request.user.organization, as_of, request.user, int(request.data.get("due_days", 15)))
        return Response({"created": len(invs), "invoices": [i.number for i in invs]}, status=201)


class _ReadingTool(APIView):
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "utilities"
    write_roles = TECH


class ReadingSheetView(_ReadingTool):
    """GET: every active meter with its last reading (the monthly readings screen)."""
    def get(self, request):
        return Response(bulk.sheet(request.user.organization))


class ReadingBulkView(_ReadingTool):
    """POST {date, rows:[{meter, reading, date?}]}: save the filled boxes; rows with a problem come back with the reason."""
    def post(self, request):
        rows = request.data.get("rows") or []
        if not isinstance(rows, list):
            raise DomainError("rows must be a list.")
        return Response(bulk.record_many(request.user.organization, rows, _day(request.data.get("date")), request.user))


class ReadingImportView(_ReadingTool):
    """POST (multipart) file=.csv/.xlsx [+ date]: read the file and save every good row."""
    def post(self, request):
        f = request.FILES.get("file")
        if not f:
            raise DomainError("Choose a .csv or .xlsx file.")
        rows = bulk.parse_upload(f)
        return Response(bulk.record_many(request.user.organization, rows, _day(request.data.get("date")), request.user))


class ReadingTemplateView(_ReadingTool):
    """GET ?fmt=xlsx|csv: a sheet with one line per meter and its previous reading, ready to fill."""
    def get(self, request):
        data, ctype, name = bulk.template(request.user.organization, "csv" if request.query_params.get("fmt") == "csv" else "xlsx")
        r = HttpResponse(data, content_type=ctype)
        r["Content-Disposition"] = f'attachment; filename="{name}"'
        return r


class _BillTool(_ReadingTool):
    write_roles = TECH + FIN


class BillSheetView(_BillTool):
    """GET: every tenant meter with its last billed period (the monthly bills screen)."""
    def get(self, request):
        return Response(bulk.bill_sheet(request.user.organization))


class BillBulkView(_BillTool):
    """POST {start, end, rows:[{meter_id, amount, reference?, start?, end?}]}: save the filled boxes."""
    def post(self, request):
        rows = request.data.get("rows") or []
        if not isinstance(rows, list):
            raise DomainError("rows must be a list.")
        return Response(bulk.record_bills_many(request.user.organization, rows, _day(request.data.get("start")), _day(request.data.get("end")), request.user))


class BillImportView(_BillTool):
    """POST (multipart) file=.csv/.xlsx [+ start, end]: read the file and save every good row."""
    def post(self, request):
        f = request.FILES.get("file")
        if not f:
            raise DomainError("Choose a .csv or .xlsx file.")
        rows = bulk.parse_bill_upload(f)
        return Response(bulk.record_bills_many(request.user.organization, rows, _day(request.data.get("start")), _day(request.data.get("end")), request.user))


class BillTemplateView(_BillTool):
    def get(self, request):
        data, ctype, name = bulk.bill_template(request.user.organization, "csv" if request.query_params.get("fmt") == "csv" else "xlsx")
        r = HttpResponse(data, content_type=ctype)
        r["Content-Disposition"] = f'attachment; filename="{name}"'
        return r


def _day(v):
    try:
        return date.fromisoformat(v) if v else None
    except ValueError:
        raise DomainError("Dates are written YYYY-MM-DD.")
