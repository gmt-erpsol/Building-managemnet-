from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.api import OrgScopedViewSet
from apps.core.models import Role

from . import services
from .models import Building, Floor, Property, Unit, Zone
from .serializers import (BuildingSerializer, FloorReclassificationSerializer, FloorSerializer,
                          PropertySerializer, ReclassifyInput, UnitSerializer, ZoneSerializer)

WRITERS = (Role.MALL_MANAGER, Role.PROPERTY_MANAGER, Role.LEASING_OFFICER)


class PropertyViewSet(OrgScopedViewSet):
    queryset = Property.objects.all()
    serializer_class = PropertySerializer
    module_key = "properties"
    write_roles = (Role.MALL_MANAGER, Role.PROPERTY_MANAGER)
    filterset_fields = ["kind", "is_active"]
    search_fields = ["name", "code", "city"]


class BuildingViewSet(OrgScopedViewSet):
    queryset = Building.objects.all()
    serializer_class = BuildingSerializer
    module_key = "properties"
    write_roles = (Role.MALL_MANAGER, Role.PROPERTY_MANAGER)
    filterset_fields = ["property"]

    @action(detail=True, methods=["get"])
    def stacking(self, request, pk=None):
        return Response(services.stacking_plan(self.get_object()))


class FloorViewSet(OrgScopedViewSet):
    queryset = Floor.objects.all()
    serializer_class = FloorSerializer
    module_key = "properties"
    write_roles = (Role.MALL_MANAGER, Role.PROPERTY_MANAGER)
    action_roles = {"reclassify": (Role.MALL_MANAGER, Role.PROPERTY_MANAGER)}
    filterset_fields = ["building", "intended_usage", "status"]

    @action(detail=True, methods=["post"])
    def reclassify(self, request, pk=None):
        floor = self.get_object()
        data = ReclassifyInput(data=request.data)
        data.is_valid(raise_exception=True)
        services.reclassify_floor(floor, data.validated_data["usage"], request.user, data.validated_data["reason"])
        return Response(FloorSerializer(floor).data)

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        qs = self.get_object().reclassifications.order_by("-created_at")
        return Response(FloorReclassificationSerializer(qs, many=True).data)


class ZoneViewSet(OrgScopedViewSet):
    queryset = Zone.objects.all()
    serializer_class = ZoneSerializer
    module_key = "properties"
    write_roles = (Role.MALL_MANAGER, Role.PROPERTY_MANAGER)
    filterset_fields = ["floor"]


class UnitViewSet(OrgScopedViewSet):
    queryset = Unit.objects.select_related("floor__building")
    serializer_class = UnitSerializer
    module_key = "properties"
    write_roles = WRITERS
    filterset_fields = ["floor", "zone", "status", "unit_type", "floor__building"]
    search_fields = ["code"]
