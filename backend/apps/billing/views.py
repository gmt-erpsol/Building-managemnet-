from datetime import date

from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import DomainError
from apps.core.models import Role
from apps.core.permissions import ModuleLicensed, OrgRolePermission
from apps.leasing.models import Lease, Tenant

from . import services
from apps.core.api import OrgScopedViewSet

from .models import Invoice, Payment, Penalty, PenaltyPolicy
from .serializers import InvoiceSerializer, PaymentSerializer, PenaltyPolicySerializer, PenaltySerializer

BILLERS = (Role.ACCOUNTANT, Role.FINANCE_MANAGER)
CASH = BILLERS + (Role.CASHIER,)


def _d(v, default=None):
    return date.fromisoformat(v) if v else default


class _Base:
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "billing"

    def org_qs(self):
        qs = super().get_queryset()
        oid = self.request.user.organization_id
        return qs.filter(organization_id=oid) if oid else qs.none()


class InvoiceViewSet(_Base, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = Invoice.objects.select_related("tenant").prefetch_related("lines")
    serializer_class = InvoiceSerializer
    write_roles = BILLERS
    filterset_fields = ["status", "tenant", "kind", "lease"]
    search_fields = ["number", "tenant__legal_name", "tenant__trade_name"]

    def get_queryset(self):
        return self.org_qs()

    @action(detail=True, methods=["post"], url_path="credit-note")
    def credit_note(self, request, pk=None):
        cn = services.create_credit_note(self.get_object(), request.data.get("amount", 0), request.data.get("reason", ""),
                                         _d(request.data.get("date"), date.today()), request.user)
        return Response(InvoiceSerializer(cn).data, status=201)


class PaymentViewSet(_Base, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                     viewsets.GenericViewSet):
    queryset = Payment.objects.select_related("tenant")
    serializer_class = PaymentSerializer
    write_roles = CASH
    filterset_fields = ["tenant", "purpose", "method"]
    search_fields = ["number", "reference", "tenant__legal_name"]

    def get_queryset(self):
        return self.org_qs()

    def create(self, request, *a, **k):
        d = request.data
        tenant = Tenant.objects.filter(organization=request.user.organization, pk=d.get("tenant")).first()
        if tenant is None:
            raise DomainError("Unknown tenant.")
        invoice = None
        if d.get("invoice"):
            invoice = Invoice.objects.filter(organization=request.user.organization, pk=d["invoice"], tenant=tenant).first()
            if invoice is None:
                raise DomainError("Unknown invoice for this tenant.")
        lease = None
        if d.get("lease"):
            lease = Lease.objects.filter(organization=request.user.organization, pk=d["lease"], tenant=tenant).first()
        p = services.record_payment(org=request.user.organization, tenant=tenant, amount=d.get("amount", 0),
                                    method=d.get("method", "cash"), date=_d(d.get("date"), date.today()),
                                    reference=d.get("reference", ""), purpose=d.get("purpose", "rent"), lease=lease,
                                    invoice=invoice, memo=d.get("memo", ""), user=request.user, withheld=d.get("withheld") or 0)
        return Response(PaymentSerializer(p).data, status=201)


class _Rep(APIView):
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "billing"


class BillingRunView(_Rep):
    """POST {as_of}: generate every invoice due up to that date. Safe to run repeatedly."""
    write_roles = BILLERS

    def post(self, request):
        invs = services.generate_invoices(request.user.organization, _d(request.data.get("as_of"), date.today()), request.user, use_run_date=bool(request.data.get("use_run_date")))
        return Response({"created": len(invs), "invoices": [i.number for i in invs]}, status=201)


class StatementView(_Rep):
    def get(self, request):
        t = Tenant.objects.filter(organization=request.user.organization, pk=request.query_params.get("tenant")).first()
        if t is None:
            raise DomainError("Choose a tenant.")
        return Response(services.tenant_statement(request.user.organization, t, _d(request.query_params.get("start")),
                                                  _d(request.query_params.get("end"))))


class TenantWithholdingView(_Rep):
    def get(self, request):
        return Response(services.tenant_withholding_summary(request.user.organization))


class AgingView(_Rep):
    def get(self, request):
        return Response(services.aging(request.user.organization, _d(request.query_params.get("as_of"), date.today())))


class PenaltyPolicyViewSet(OrgScopedViewSet):
    queryset = PenaltyPolicy.objects.all()
    serializer_class = PenaltyPolicySerializer
    module_key = "billing"
    write_roles = (Role.FINANCE_MANAGER,)


class PenaltyViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = Penalty.objects.select_related("invoice__tenant", "penalty_invoice")
    serializer_class = PenaltySerializer
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = "billing"
    write_roles = BILLERS
    action_roles = {"run": BILLERS, "waive": (Role.FINANCE_MANAGER,)}
    filterset_fields = ["waived"]

    def get_queryset(self):
        oid = self.request.user.organization_id
        return super().get_queryset().filter(organization_id=oid) if oid else Penalty.objects.none()

    @action(detail=False, methods=["post"])
    def run(self, request):
        r = services.assess_penalties(request.user.organization, _d(request.data.get("as_of"), date.today()), request.user)
        return Response(r, status=201)

    @action(detail=True, methods=["post"])
    def waive(self, request, pk=None):
        return Response(PenaltySerializer(services.waive_penalty(self.get_object(), request.data.get("reason", ""), request.user)).data)
