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
    queryset = Invoice.objects.select_related("tenant", "lease", "original_invoice").prefetch_related("lines", "allocations__payment", "allocations__credit_note")
    serializer_class = InvoiceSerializer
    write_roles = BILLERS
    action_roles = {"void": BILLERS}
    filterset_fields = ["status", "tenant", "kind", "lease"]
    search_fields = ["number", "tenant__legal_name", "tenant__trade_name"]

    def get_queryset(self):
        return self.org_qs()

    def partial_update(self, request, *a, **k):
        """A posted invoice's amounts are in the books. The due date and the note can be changed (nothing is posted)."""
        inv, d = self.get_object(), request.data
        if set(d.keys()) - {"due_date", "memo"}:
            raise DomainError("Only the due date and the note can be changed on an issued invoice. To correct an amount, issue a credit note.")
        due = _d(d.get("due_date"), inv.due_date)
        if due < inv.issue_date:
            raise DomainError("The due date cannot be before the issue date.")
        before = (str(inv.due_date), inv.memo)
        inv.due_date, inv.memo = due, str(d.get("memo", inv.memo))[:300]
        inv.save(update_fields=["due_date", "memo"])
        from apps.core.models import record_audit
        record_audit(request.user, "invoice.update", inv, was=list(before))
        return Response(InvoiceSerializer(inv).data)

    update = partial_update

    @action(detail=True, methods=["post"])
    def void(self, request, pk=None):
        from apps.core.approvals import gate
        inv0 = self.get_object()
        blocked = gate(request, "invoice.void", f"invoice:{inv0.pk}", inv0.total, f"Void invoice {inv0.number}")
        if blocked:
            return blocked
        inv = services.void_invoice(inv0, request.data.get("reason", ""), _d(request.data.get("date")), request.user)
        return Response(InvoiceSerializer(inv).data)

    @action(detail=True, methods=["post"], url_path="credit-note")
    def credit_note(self, request, pk=None):
        from apps.core.approvals import gate
        inv0 = self.get_object()
        blocked = gate(request, "invoice.credit_note", f"cn:{inv0.pk}", request.data.get("amount", 0), f"Credit note on invoice {inv0.number}")
        if blocked:
            return blocked
        cn = services.create_credit_note(inv0, request.data.get("amount", 0), request.data.get("reason", ""),
                                         _d(request.data.get("date"), date.today()), request.user)
        return Response(InvoiceSerializer(cn).data, status=201)


class PaymentViewSet(_Base, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                     viewsets.GenericViewSet):
    queryset = Payment.objects.select_related("tenant", "lease").prefetch_related("allocations__invoice")
    serializer_class = PaymentSerializer
    write_roles = CASH
    action_roles = {"void": BILLERS}
    filterset_fields = ["tenant", "purpose", "method"]
    search_fields = ["number", "reference", "tenant__legal_name"]

    def get_queryset(self):
        return self.org_qs()

    def partial_update(self, request, *a, **k):
        """A receipt's amounts are in the books. The reference (cheque / transfer number) and the note can be corrected."""
        pay, d = self.get_object(), request.data
        if set(d.keys()) - {"reference", "memo"}:
            raise DomainError("Only the reference and the note can be changed on a recorded receipt. To correct an amount, ask finance to reverse it.")
        ref = str(d.get("reference", pay.reference) or "").strip()[:100]
        if ref and Payment.objects.filter(organization=pay.organization, method=pay.method, reference=ref).exclude(pk=pay.pk).exists():
            raise DomainError("A payment with this method and reference already exists (duplicate).")
        before = (pay.reference, pay.memo)
        pay.reference, pay.memo = ref, str(d.get("memo", pay.memo) or "")[:300]
        pay.save(update_fields=["reference", "memo"])
        from apps.core.models import record_audit
        record_audit(request.user, "payment.update", pay, was=list(before))
        return Response(PaymentSerializer(pay).data)

    update = partial_update

    @action(detail=True, methods=["post"])
    def void(self, request, pk=None):
        p = services.void_payment(self.get_object(), request.data.get("reason", ""), _d(request.data.get("date")), request.user)
        return Response(PaymentSerializer(p).data)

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
        from apps.core.approvals import gate
        pen = self.get_object()
        blocked = gate(request, "penalty.waive", f"penalty:{pen.pk}", pen.amount, f"Waive penalty {pen.pk}")
        if blocked:
            return blocked
        return Response(PenaltySerializer(services.waive_penalty(pen, request.data.get("reason", ""), request.user)).data)
