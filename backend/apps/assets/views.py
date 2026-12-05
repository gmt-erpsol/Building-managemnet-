from datetime import date

from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.construction.models import Project
from apps.core.api import OrgScopedViewSet
from apps.core.exceptions import DomainError
from apps.core.models import Role
from apps.core.permissions import FINANCE_READ, ModuleLicensed, OrgRolePermission
from apps.properties.models import Building, Floor, Property

from . import serializers as s
from . import services
from .defaults import ensure_defaults_once, install_standard_classes
from .models import AssetCategory, FixedAsset

FIN = (Role.ACCOUNTANT, Role.FINANCE_MANAGER)


def _d(v, default=None):
    return date.fromisoformat(v) if v else default


class AssetViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    queryset = FixedAsset.objects.select_related("property", "project")
    serializer_class = s.AssetSerializer
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "accounting"
    read_roles = FINANCE_READ
    write_roles = FIN
    action_roles = {"run": FIN, "create_asset": FIN, "dispose": FIN, "edit_asset": FIN}
    search_fields = ["code", "name"]

    def get_queryset(self):
        oid = self.request.user.organization_id
        return super().get_queryset().filter(organization_id=oid) if oid else FixedAsset.objects.none()

    def _ref(self, model, pk, what):
        o = model.objects.filter(organization=self.request.user.organization, pk=pk).first()
        if o is None:
            raise DomainError(f"Unknown {what}.")
        return o

    @action(detail=False, methods=["post"], url_path="create")
    def create_asset(self, request):
        d = request.data
        a = services.register_asset(
            request.user.organization, d.get("code", ""), d.get("name", ""), d.get("cost", 0), d.get("life_months") or 0, _d(d.get("in_service_date")),
            salvage_value=d.get("salvage_value") or 0, property=self._ref(Property, d["property"], "property") if d.get("property") else None,
            project=self._ref(Project, d["project"], "project") if d.get("project") else None, category=d.get("category", ""),
            opening=bool(d.get("opening")), depreciated_through=_d(d.get("depreciated_through")), user=request.user,
            building=self._ref(Building, d["building"], "building") if d.get("building") else None,
            floor=self._ref(Floor, d["floor"], "floor") if d.get("floor") else None, purchase_method=d.get("purchase_method") or None,
            asset_category=self._ref(AssetCategory, d["asset_category"], "asset class") if d.get("asset_category") else None,
            method=d.get("method") or None, rate_percent=d.get("rate_percent") or None, in_ledger=bool(d.get("in_ledger")))
        return Response(s.AssetSerializer(a).data, status=201)

    @action(detail=False, methods=["post"])
    def run(self, request):
        return Response(services.run_depreciation(request.user.organization, _d(request.data.get("as_of"), date.today()), request.user), status=201)

    @action(detail=True, methods=["post"])
    def dispose(self, request, pk=None):
        from apps.core.approvals import gate
        d = request.data
        asset0 = self.get_object()
        blocked = gate(request, "asset.dispose", f"dispose:{asset0.pk}", asset0.cost, f"Dispose of asset {asset0.pk}")
        if blocked:
            return blocked
        a = services.dispose_asset(asset0, _d(d.get("date"), date.today()), d.get("proceeds") or 0, d.get("method", "bank_transfer"),
                                   d.get("reference", ""), request.user)
        return Response(s.AssetSerializer(a).data)

    def perform_destroy(self, instance):
        services.delete_asset(instance, self.request.user)

    @action(detail=True, methods=["post"], url_path="edit")
    def edit_asset(self, request, pk=None):
        allowed = ("name", "category", "property", "building", "floor", "method", "rate_percent", "life_months", "salvage_value", "asset_category", "cost", "code", "in_service_date")
        a = services.update_asset(self.get_object(), request.user, **{k: v for k, v in request.data.items() if k in allowed})
        return Response(s.AssetSerializer(a).data)

    @action(detail=True, methods=["get"])
    def entries(self, request, pk=None):
        return Response(s.EntrySerializer(self.get_object().entries.all(), many=True).data)

    @action(detail=False, methods=["get"])
    def register(self, request):
        return Response(services.register(request.user.organization))


class AssetCategoryViewSet(OrgScopedViewSet):
    """Depreciation setup: asset classes with their method, life / rate and residual %."""
    queryset = AssetCategory.objects.all()
    serializer_class = s.AssetCategorySerializer
    module_key = "accounting"
    read_roles = FINANCE_READ
    write_roles = FIN
    search_fields = ["code", "name"]

    def list(self, request, *args, **kwargs):
        ensure_defaults_once(request.user.organization)   # first visit: standard classes appear, editable afterwards
        return super().list(request, *args, **kwargs)

    @action(detail=False, methods=["post"], url_path="load-standard")
    def load_standard(self, request):
        """Add any standard class that is missing (matched by code). Existing classes are never changed."""
        n = install_standard_classes(request.user.organization)
        return Response({"created": n})

    def perform_destroy(self, instance):
        if instance.assets.exists():
            raise DomainError("Assets use this class. Switch it to inactive instead of deleting it.")
        super().perform_destroy(instance)
