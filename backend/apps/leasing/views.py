from datetime import date

from django.db import transaction
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.billing import services as billing
from apps.billing.models import Payment
from apps.billing.serializers import PaymentSerializer
from apps.core.api import OrgScopedViewSet
from apps.core.exceptions import DomainError
from apps.core.models import Role, record_audit

from . import services
from .models import Lease, Tenant
from .serializers import LeaseSerializer, ScheduleItemSerializer, TenantSerializer

LEASING = (Role.MALL_MANAGER, Role.PROPERTY_MANAGER, Role.LEASING_OFFICER)
APPROVERS = (Role.MALL_MANAGER, Role.PROPERTY_MANAGER)


class TenantViewSet(OrgScopedViewSet):
    queryset = Tenant.objects.all()
    serializer_class = TenantSerializer
    module_key = "leasing"
    write_roles = LEASING
    action_roles = {"approve": APPROVERS, "suspend": APPROVERS}
    filterset_fields = ["status", "kind"]
    search_fields = ["legal_name", "trade_name", "tin", "phone"]

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        t = self.get_object()
        t.status = Tenant.Status.APPROVED
        t.save(update_fields=["status"])
        record_audit(request.user, "tenant.approve", t)
        return Response(TenantSerializer(t).data)

    @action(detail=True, methods=["post"])
    def suspend(self, request, pk=None):
        t = self.get_object()
        t.status = Tenant.Status.SUSPENDED
        t.save(update_fields=["status"])
        record_audit(request.user, "tenant.suspend", t)
        return Response(TenantSerializer(t).data)


class LeaseViewSet(OrgScopedViewSet):
    queryset = Lease.objects.select_related("tenant", "unit__floor__building")
    serializer_class = LeaseSerializer
    module_key = "leasing"
    write_roles = LEASING
    action_roles = {"activate": APPROVERS, "terminate": APPROVERS, "renew": LEASING,
                    "settle_deposit": (Role.FINANCE_MANAGER, Role.ACCOUNTANT) + APPROVERS,
                    "deposit": (Role.CASHIER, Role.ACCOUNTANT, Role.FINANCE_MANAGER) + LEASING}
    filterset_fields = ["status", "tenant", "unit"]
    search_fields = ["contract_no", "tenant__legal_name", "tenant__trade_name"]

    def destroy(self, request, *a, **k):
        if self.get_object().status != Lease.Status.DRAFT:
            raise DomainError("Only draft leases can be deleted.")
        return super().destroy(request, *a, **k)

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        return Response(LeaseSerializer(services.activate_lease(self.get_object(), request.user)).data)

    @action(detail=True, methods=["post"])
    def terminate(self, request, pk=None):
        from apps.core.approvals import gate
        d = request.data.get("date")
        lease0 = self.get_object()
        blocked = gate(request, "lease.terminate", f"terminate:{lease0.pk}", 0, f"End lease {lease0.pk}")
        if blocked:
            return blocked
        lease = services.terminate_lease(lease0, date.fromisoformat(d) if d else date.today(),
                                         request.data.get("reason", ""), request.user)
        return Response(LeaseSerializer(lease).data)

    @action(detail=True, methods=["post"])
    def renew(self, request, pk=None):
        new = services.renew_lease(self.get_object(), date.fromisoformat(request.data["new_end_date"]),
                                   request.data.get("monthly_rent"), request.user)
        return Response(LeaseSerializer(new).data, status=201)

    @action(detail=True, methods=["get"])
    def schedule(self, request, pk=None):
        return Response(ScheduleItemSerializer(self.get_object().schedule.select_related("invoice"), many=True).data)

    @action(detail=True, methods=["post"])
    def deposit(self, request, pk=None):
        """Collect the security deposit (recorded as a liability, never as income)."""
        lease = self.get_object()
        p = billing.record_payment(org=lease.organization, tenant=lease.tenant, lease=lease, purpose="deposit",
                                   amount=request.data["amount"], method=request.data.get("method", "cash"),
                                   date=date.fromisoformat(request.data.get("date") or str(date.today())),
                                   reference=request.data.get("reference", ""), user=request.user)
        return Response(PaymentSerializer(p).data, status=201)

    @action(detail=True, methods=["post"], url_path="settle-deposit")
    def settle_deposit(self, request, pk=None):
        from apps.core.approvals import gate
        d = request.data
        lease0 = self.get_object()
        blocked = gate(request, "deposit.settle", f"deposit:{lease0.pk}", d.get("refund", 0), f"Settle deposit of lease {lease0.pk}")
        if blocked:
            return blocked
        lease = billing.settle_deposit(lease0, d.get("refund", 0), d.get("apply_to_arrears", 0),
                                       d.get("deduction_income", 0), date.fromisoformat(d.get("date") or str(date.today())),
                                       request.user, refund_method=d.get("refund_method", ""))
        return Response(LeaseSerializer(lease).data)
