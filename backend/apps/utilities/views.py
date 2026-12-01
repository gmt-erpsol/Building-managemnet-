from datetime import date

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
from . import services
from .models import Meter, MeterReading, ServiceChargePool, ServiceChargeShare, UtilityCharge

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
