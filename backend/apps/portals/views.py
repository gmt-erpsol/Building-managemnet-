from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import mixins, viewsets

from apps.billing import services as billing
from apps.billing.models import Invoice, Payment
from apps.billing.serializers import InvoiceSerializer, PaymentSerializer
from apps.core.api import OrgScopedViewSet
from apps.core.exceptions import DomainError
from apps.core.models import PORTAL_ROLES, Role
from apps.core.permissions import ModuleLicensed, OrgRolePermission
from apps.hotel import services as hotel
from apps.hotel.models import Guest, Reservation
from apps.hotel.serializers import ReservationSerializer
from apps.leasing.models import Lease, Tenant
from apps.leasing.serializers import LeaseSerializer
from apps.maintenance import services as maint
from apps.maintenance.models import WorkOrder

from . import services
from .models import PortalAccount


class IsPortalUser(BasePermission):
    message = "Portal access only."

    def has_permission(self, request, view):
        u = request.user
        return bool(u.is_authenticated and u.role in PORTAL_ROLES and PortalAccount.objects.filter(user=u).exists())


class AccountSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    active = serializers.BooleanField(source="user.is_active", read_only=True)
    subject = serializers.SerializerMethodField()

    class Meta:
        model = PortalAccount
        fields = ["id", "username", "active", "tenant", "guest", "subject"]

    def get_subject(self, a):
        return str(a.tenant) if a.tenant_id else a.guest.full_name


class AccountViewSet(mixins.ListModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """Staff-side management of portal logins."""
    queryset = PortalAccount.objects.select_related("user", "tenant", "guest")
    serializer_class = AccountSerializer
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "portals"
    write_roles = (Role.MALL_MANAGER, Role.PROPERTY_MANAGER, Role.LEASING_OFFICER, Role.HOTEL_MANAGER, Role.RECEPTIONIST)
    action_roles = {"create_account": write_roles, "deactivate": write_roles, "activate": write_roles, "set_password": write_roles}

    def get_queryset(self):
        oid = self.request.user.organization_id
        return super().get_queryset().filter(organization_id=oid) if oid else PortalAccount.objects.none()

    def perform_destroy(self, instance):
        services.delete_account(instance, self.request.user)

    @action(detail=False, methods=["post"], url_path="create")
    def create_account(self, request):
        org, d = request.user.organization, request.data
        tenant = Tenant.objects.filter(organization=org, pk=d.get("tenant")).first() if d.get("tenant") else None
        guest = Guest.objects.filter(organization=org, pk=d.get("guest")).first() if d.get("guest") else None
        a = services.create_account(org, d.get("username", "").strip(), d.get("password", ""), tenant, guest, request.user)
        return Response(AccountSerializer(a).data, status=201)

    @action(detail=True, methods=["post"], url_path="set-password")
    def set_password(self, request, pk=None):
        services.reset_password(self.get_object(), request.data.get("password", ""), request.user)
        return Response({"ok": True})

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        return Response(AccountSerializer(services.set_active(self.get_object(), False, request.user)).data)

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        return Response(AccountSerializer(services.set_active(self.get_object(), True, request.user)).data)


class _P(APIView):
    permission_classes = [IsAuthenticated, ModuleLicensed, IsPortalUser]
    module_key = "portals"

    @property
    def acct(self):
        return PortalAccount.objects.select_related("tenant", "guest").get(user=self.request.user)


class MeView(_P):
    def get(self, request):
        a = self.acct
        return Response({"kind": "tenant" if a.tenant_id else "guest", "name": str(a.tenant) if a.tenant_id else a.guest.full_name})


class InvoicesView(_P):
    def get(self, request):
        a = self.acct
        if not a.tenant_id:
            return Response([])
        return Response(InvoiceSerializer(Invoice.objects.filter(organization=a.organization, tenant=a.tenant).prefetch_related("lines"), many=True).data)


class PaymentsView(_P):
    def get(self, request):
        a = self.acct
        return Response(PaymentSerializer(Payment.objects.filter(organization=a.organization, tenant=a.tenant), many=True).data if a.tenant_id else [])


class StatementView(_P):
    def get(self, request):
        a = self.acct
        if not a.tenant_id:
            return Response({"rows": [], "closing_balance": 0})
        return Response(billing.tenant_statement(a.organization, a.tenant))


class _PortalLeaseSerializer(serializers.ModelSerializer):
    """What a tenant may see of his own lease. Internal notes, deposit bookkeeping and renewal links stay with the landlord."""
    unit_code = serializers.CharField(source="unit.code", read_only=True)

    class Meta:
        model = Lease
        fields = ["id", "contract_no", "unit", "unit_code", "start_date", "end_date", "monthly_rent", "service_charge", "security_deposit",
                  "payment_frequency", "status"]
        read_only_fields = fields


class LeasesView(_P):
    def get(self, request):
        a = self.acct
        if not a.tenant_id:
            return Response([])
        return Response(_PortalLeaseSerializer(Lease.objects.filter(organization=a.organization, tenant=a.tenant).exclude(status="draft").select_related("unit"), many=True).data)


class _WOSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkOrder
        fields = ["id", "number", "title", "description", "status", "priority", "unit", "created_at"]


class RequestsView(_P):
    def get(self, request):
        a = self.acct
        if not a.tenant_id:
            return Response([])
        # only the requests this login raised: never those of earlier or other tenants of the same unit
        return Response(_WOSerializer(WorkOrder.objects.filter(organization=a.organization, channel="portal", requested_by=request.user), many=True).data)

    def post(self, request):
        a = self.acct
        if not a.tenant_id:
            raise DomainError("Only tenants can submit maintenance requests.")
        lease = Lease.objects.filter(organization=a.organization, tenant=a.tenant, status="active", unit_id=request.data.get("unit")).select_related("unit__floor__building__property").first()
        if lease is None:
            raise DomainError("Choose one of your own leased units.")
        title = (request.data.get("title") or "").strip()
        if not title:
            raise DomainError("Please describe the problem.")
        wo = maint.create_work_order(org=a.organization, property=lease.unit.floor.building.property, unit=lease.unit, title=title[:200],
                                     description=request.data.get("description", ""), channel="portal", user=request.user)
        return Response(_WOSerializer(wo).data, status=201)


class StaysView(_P):
    def get(self, request):
        a = self.acct
        if not a.guest_id:
            return Response([])
        return Response(ReservationSerializer(Reservation.objects.filter(organization=a.organization, guest=a.guest), many=True, context={"request": request}).data)


class FolioView(_P):
    def get(self, request, pk):
        a = self.acct
        res = Reservation.objects.filter(organization=a.organization, guest_id=a.guest_id, pk=pk).first() if a.guest_id else None
        if res is None:
            raise DomainError("Reservation not found.")
        from apps.hotel import serializers as hs
        return Response({"charges": hs.ChargeSerializer(res.charges.all(), many=True).data,
                         "payments": hs.FolioPaymentSerializer(res.payments.all(), many=True).data, **hotel.folio(res)})
