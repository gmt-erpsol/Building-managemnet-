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
    stay = serializers.CharField(source="reservation.number", read_only=True, default="")
    stay_password = serializers.SerializerMethodField()

    class Meta:
        model = PortalAccount
        fields = ["id", "username", "active", "tenant", "guest", "subject", "code", "must_change_password", "stay", "stay_password", "ended_at", "created_at"]

    def get_stay_password(self, a):
        """The stay password is history that the front desk may read and reprint; billing staff do not see guests' passwords."""
        req = self.context.get("request")
        u = getattr(req, "user", None)
        ok = u is not None and (u.role in (Role.COMPANY_ADMIN, Role.HOTEL_MANAGER, Role.RECEPTIONIST, Role.RESERVATION_OFFICER, Role.MALL_MANAGER) or u.is_superuser or u.custom_role_id)
        return a.stay_password if ok else ""

    def get_subject(self, a):
        return str(a.tenant) if a.tenant_id else a.guest.full_name


class AccountViewSet(mixins.ListModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """Staff-side management of portal logins."""
    queryset = PortalAccount.objects.select_related("user", "tenant", "guest", "reservation").order_by("-id")
    serializer_class = AccountSerializer
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "portals"
    # tenant logins: billing and leasing staff; guest logins: front desk. Managers do both. (_may_manage checks the kind per request)
    TENANT_ROLES = (Role.MALL_MANAGER, Role.PROPERTY_MANAGER, Role.LEASING_OFFICER, Role.ACCOUNTANT, Role.FINANCE_MANAGER, Role.CASHIER)
    GUEST_ROLES = (Role.HOTEL_MANAGER, Role.RECEPTIONIST, Role.RESERVATION_OFFICER, Role.MALL_MANAGER)
    write_roles = tuple(dict.fromkeys(TENANT_ROLES + GUEST_ROLES))
    action_roles = {"create_account": write_roles, "deactivate": write_roles, "activate": write_roles, "set_password": write_roles, "reissue": write_roles, "stay_login": write_roles}

    def _may_manage(self, tenant_side):
        u = self.request.user
        if u.role == Role.COMPANY_ADMIN or u.is_superuser or u.custom_role_id:     # custom roles were already decided by the permission class
            return
        if u.role not in (self.TENANT_ROLES if tenant_side else self.GUEST_ROLES):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Tenant logins are handled by billing and leasing staff; guest logins by the front desk." if tenant_side
                                   else "Guest logins are handled by the front desk; tenant logins by billing and leasing staff.")

    def get_object(self):
        a = super().get_object()
        if self.action in ("set_password", "deactivate", "activate", "reissue", "destroy"):
            self._may_manage(bool(a.tenant_id))
        return a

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
        if guest is not None:
            raise DomainError("Guest logins are made automatically at check-in, one for each stay. Open the reservation to print it.")
        self._may_manage(tenant is not None)
        a = services.create_account(org, d.get("username", ""), d.get("password", ""), tenant, guest, request.user)
        return Response({**AccountSerializer(a).data, "slip": services.slip(a, a.plain_password)}, status=201)

    @action(detail=True, methods=["post"])
    def reissue(self, request, pk=None):
        """New temporary password and a slip to print."""
        a = self.get_object()
        if a.reservation_id:                      # a stay login keeps its username and password: print the same slip again
            if a.ended_at:
                raise DomainError("This stay has ended, so its login is switched off.")
            return Response({**AccountSerializer(a, context={"request": request}).data, "slip": services.slip(a, a.stay_password)})
        a = services.reissue(a, request.user)
        return Response({**AccountSerializer(a).data, "slip": services.slip(a, a.plain_password)})

    @action(detail=False, methods=["post"], url_path="stay-login")
    def stay_login(self, request):
        """The login slip of a checked-in guest's stay (made now when the stay has none yet)."""
        want = request.data.get("reservation")
        qs = Reservation.objects.filter(organization_id=request.user.organization_id).select_related("hotel", "guest", "organization")
        res = (qs.filter(pk=want).first() if str(want).isdigit() else qs.filter(number=str(want)).first()) if want not in (None, "") else None
        if res is None:
            raise DomainError(f"Unknown reservation (received {want!r}).")
        self._may_manage(False)
        a = services.issue_stay_login(res, request.user)
        return Response({**AccountSerializer(a, context={"request": request}).data, "slip": services.slip(a, a.stay_password)})

    @action(detail=True, methods=["post"], url_path="set-password")
    def set_password(self, request, pk=None):
        a = self.get_object()
        if a.ended_at:
            raise DomainError("This stay has ended, so its login is switched off.")
        services.reset_password(a, request.data.get("password", ""), request.user)
        if a.reservation_id:
            a.stay_password = request.data.get("password", "")
            a.save(update_fields=["stay_password"])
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
        return Response({"kind": "tenant" if a.tenant_id else "guest", "name": str(a.tenant) if a.tenant_id else a.guest.full_name,
                         "must_change_password": a.must_change_password})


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
