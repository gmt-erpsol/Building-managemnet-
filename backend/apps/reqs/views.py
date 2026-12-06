from datetime import date
from decimal import Decimal

from django.db.models import Q
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core import approvals
from apps.core.api import OrgScopedViewSet
from apps.core.exceptions import DomainError
from apps.core.models import PORTAL_ROLES, Role

from . import services
from .models import TYPES, Request
from .serializers import RequestListSerializer, RequestSerializer

STAFF = tuple(r for r in Role if r not in PORTAL_ROLES)
STORE = (Role.STOREKEEPER, Role.PROCUREMENT_OFFICER, Role.MAINTENANCE_MANAGER, Role.CONSTRUCTION_MANAGER, Role.PROJECT_MANAGER, Role.FINANCE_MANAGER,
         Role.ACCOUNTANT, Role.PROPERTY_MANAGER, Role.MALL_MANAGER, Role.HOTEL_MANAGER)
FULFIL = STORE + (Role.RECEPTIONIST, Role.HOUSEKEEPING_SUPERVISOR, Role.LEASING_OFFICER)
OVERSIGHT = {Role.COMPANY_ADMIN, Role.MALL_MANAGER, Role.FINANCE_MANAGER, Role.ACCOUNTANT, Role.AUDITOR, Role.PROCUREMENT_OFFICER, Role.STOREKEEPER}


def _d(v, default=None):
    return date.fromisoformat(v) if v else default


class RequestViewSet(OrgScopedViewSet):
    """One request document for purchases, store material, transfers, payments, services, assets and anything else."""
    queryset = Request.objects.select_related("requester", "outlet", "warehouse", "to_warehouse").prefetch_related("lines__item", "links", "events__by")
    module_key = None
    write_roles = STAFF
    action_roles = {"make_po": STORE, "issue": STORE, "transfer": STORE, "work_order": FULFIL, "fulfil": FULFIL, "close": FULFIL}
    filterset_fields = ["kind", "status", "source"]
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]

    def get_serializer_class(self):
        return RequestListSerializer if self.action == "list" else RequestSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        u = self.request.user
        if u.is_superuser or u.role in OVERSIGHT:
            scope = qs
        else:
            scope = qs.filter(Q(requester=u) | Q(approver_role=approvals.role_key(u)))
        view = self.request.query_params.get("view")
        if view == "mine":
            scope = scope.filter(requester=u)
        elif view == "approve":
            scope = scope.filter(status=Request.Status.SUBMITTED, approver_role=approvals.role_key(u)) if u.role != Role.COMPANY_ADMIN else scope.filter(status=Request.Status.SUBMITTED)
        elif view == "fulfil":
            scope = scope.filter(status__in=services.OPEN)
        return scope

    def create(self, request, *a, **k):
        req = services.save_request(request.user.organization, request.user, request.data)
        if request.data.get("submit"):
            services.submit(req, request.user)
        return Response(RequestSerializer(req, context={"request": request}).data, status=201)

    def update(self, request, *a, **k):
        req = services.save_request(request.user.organization, request.user, request.data, self.get_object())
        if request.data.get("submit"):
            services.submit(req, request.user)
        return Response(RequestSerializer(req, context={"request": request}).data)

    partial_update = update

    def destroy(self, request, *a, **k):
        req = self.get_object()
        if req.status != Request.Status.DRAFT or (req.requester_id != request.user.pk and request.user.role != Role.COMPANY_ADMIN):
            raise DomainError("Only your own draft can be deleted. Cancel the request instead.")
        from apps.core.models import record_audit
        record_audit(request.user, "delete", req, number=req.number)
        req.delete()
        return Response(status=204)

    def _out(self, req, extra=None, code=200):
        req.refresh_from_db()
        return Response({**RequestSerializer(req, context={"request": self.request}).data, **(extra or {})}, status=code)

    @action(detail=False, methods=["get"])
    def types(self, request):
        return Response([{"value": k, "label": v, "approver": approvals.role_label(request.user.organization, services.DEFAULT_APPROVER[k])} for k, v in TYPES])

    @action(detail=False, methods=["get"])
    def proposals(self, request):
        return Response(services.proposals(request.user.organization))

    @action(detail=False, methods=["post"], url_path="from-low-stock")
    def from_low_stock(self, request):
        """Turn the chosen low-stock proposals into ONE purchase request (items = [{item, qty}] ; empty = all proposals)."""
        org = request.user.organization
        prop = {p["item"]: p for p in services.proposals(org)}
        chosen = request.data.get("items") or [{"item": k, "qty": v["suggested"]} for k, v in prop.items()]
        if not chosen:
            raise DomainError("No item is below its reorder level.")
        lines = [{"item": c["item"], "qty": c.get("qty") or prop.get(int(c["item"]), {}).get("suggested", 1), "est_price": prop.get(int(c["item"]), {}).get("avg_cost", 0)} for c in chosen]
        req = services.save_request(org, request.user, {"kind": "purchase", "title": request.data.get("title") or "Restock low items", "source": "low_stock",
                                                         "justification": "Proposed automatically: stock is at or below the reorder level.", "lines": lines})
        if request.data.get("submit", True):
            services.submit(req, request.user)
        return self._out(req, code=201)

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        services.submit(self.get_object(), request.user)
        return self._out(self.get_object())

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        services.decide(self.get_object(), request.user, "approve", request.data.get("note", ""))
        return self._out(self.get_object())

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        services.decide(self.get_object(), request.user, "reject", request.data.get("note", ""))
        return self._out(self.get_object())

    @action(detail=True, methods=["post"], url_path="return")
    def send_back(self, request, pk=None):
        services.decide(self.get_object(), request.user, "return", request.data.get("note", ""))
        return self._out(self.get_object())

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        services.cancel(self.get_object(), request.user)
        return self._out(self.get_object())

    @action(detail=True, methods=["post"], url_path="make-po")
    def make_po(self, request, pk=None):
        from apps.procurement.models import Supplier
        sup = Supplier.objects.filter(organization=request.user.organization, pk=request.data.get("supplier")).first()
        if sup is None:
            raise DomainError("Choose the supplier.")
        po = services.make_po(self.get_object(), request.user, sup, _d(request.data.get("date"), date.today()))
        return self._out(self.get_object(), {"po_number": po.number}, 201)

    @action(detail=True, methods=["post"])
    def issue(self, request, pk=None):
        r = services.issue_from_store(self.get_object(), request.user, _d(request.data.get("date"), date.today()), request.data.get("qtys"))
        return self._out(self.get_object(), r, 201)

    @action(detail=True, methods=["post"])
    def transfer(self, request, pk=None):
        services.transfer(self.get_object(), request.user, _d(request.data.get("date"), date.today()))
        return self._out(self.get_object(), code=201)

    @action(detail=True, methods=["post"], url_path="work-order")
    def work_order(self, request, pk=None):
        from apps.properties.models import Property, Unit
        org = request.user.organization
        req = self.get_object()
        unit = Unit.objects.filter(organization=org, pk=request.data.get("unit") or req.unit_id).first()
        prop = Property.objects.filter(organization=org, pk=request.data.get("property")).first() or (unit.property if unit else None)
        if prop is None:
            from apps.properties.services import company_site
            prop = company_site(org)
        wo = services.make_work_order(req, request.user, prop, unit, request.data.get("category", "other"))
        return self._out(req, {"work_order": wo.number}, 201)

    @action(detail=True, methods=["post"])
    def fulfil(self, request, pk=None):
        services.mark_fulfilled(self.get_object(), request.user, request.data.get("note", ""), request.data.get("reference", ""))
        return self._out(self.get_object())

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        services.close(self.get_object(), request.user, request.data.get("note", ""))
        return self._out(self.get_object())

    @action(detail=False, methods=["get"])
    def counts(self, request):
        u = request.user
        base = Request.objects.filter(organization=u.organization)
        mine = base.filter(requester=u).exclude(status__in=("closed", "cancelled", "fulfilled", "rejected")).count()
        appr = base.filter(status="submitted") if u.role == Role.COMPANY_ADMIN else base.filter(status="submitted", approver_role=approvals.role_key(u))
        return Response({"mine": mine, "to_approve": appr.exclude(requester=u).count() if u.role != Role.COMPANY_ADMIN else appr.count(),
                         "to_fulfil": base.filter(status__in=services.OPEN).count() if u.role in OVERSIGHT | set(STORE) else 0})
