from datetime import date

from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api import OrgScopedViewSet
from apps.core.exceptions import DomainError
from apps.core.models import Role, User
from apps.core.permissions import ModuleLicensed, OrgRolePermission

from . import serializers as s
from . import services
from .models import PreventiveTask, WorkOrder

MGR = (Role.MAINTENANCE_MANAGER, Role.PROPERTY_MANAGER, Role.MALL_MANAGER)
TECH = MGR + (Role.MAINTENANCE_TECHNICIAN,)
REQUESTERS = TECH + (Role.LEASING_OFFICER, Role.HOTEL_MANAGER, Role.RECEPTIONIST, Role.HOUSEKEEPING_SUPERVISOR, Role.CASHIER)


class WorkOrderViewSet(OrgScopedViewSet):
    queryset = WorkOrder.objects.select_related("property", "unit", "assigned_to")
    serializer_class = s.WorkOrderSerializer
    module_key = "maintenance"
    write_roles = REQUESTERS
    action_roles = {"assign": MGR, "close": MGR, "cancel": MGR, "start": TECH, "complete": TECH}
    filterset_fields = ["status", "priority", "property", "unit", "category", "assigned_to"]
    search_fields = ["number", "title", "unit__code"]

    def destroy(self, request, *a, **k):
        raise DomainError("Work orders are never deleted; cancel them instead.")

    def perform_create(self, ser):
        ser.instance = ser.save()

    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        u = User.objects.filter(organization=request.user.organization, pk=request.data.get("user")).first()
        if u is None:
            raise DomainError("Choose a technician.")
        return Response(self.get_serializer(services.assign(self.get_object(), u, request.user)).data)

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        return Response(self.get_serializer(services.start(self.get_object(), request.user)).data)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        d = request.data
        wo = services.complete(self.get_object(), d.get("labor_cost", 0), d.get("material_cost", 0), d.get("resolution", ""),
                               date.fromisoformat(d["date"]) if d.get("date") else None, request.user)
        return Response(self.get_serializer(wo).data)

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        return Response(self.get_serializer(services.close(self.get_object(), request.user)).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return Response(self.get_serializer(services.cancel(self.get_object(), request.user)).data)


class TechniciansView(APIView):
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "maintenance"

    def get(self, request):
        qs = User.objects.filter(organization=request.user.organization, role__in=(Role.MAINTENANCE_TECHNICIAN, Role.MAINTENANCE_MANAGER), is_active=True)
        return Response([{"id": u.id, "name": u.get_full_name() or u.username, "role": u.role} for u in qs])


class PreventiveViewSet(OrgScopedViewSet):
    queryset = PreventiveTask.objects.select_related("property")
    serializer_class = s.PreventiveSerializer
    module_key = "maintenance"
    write_roles = MGR
    action_roles = {"generate": MGR}
    filterset_fields = ["property", "is_active"]

    @action(detail=False, methods=["post"])
    def generate(self, request):
        as_of = date.fromisoformat(request.data["as_of"]) if request.data.get("as_of") else date.today()
        made = services.generate_preventive(request.user.organization, as_of, request.user)
        return Response({"created": len(made), "orders": [w.number for w in made]}, status=201)
