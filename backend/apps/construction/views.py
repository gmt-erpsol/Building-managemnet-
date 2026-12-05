from datetime import date

from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounting.models import CostCenter
from apps.core.api import OrgScopedViewSet
from apps.core.exceptions import DomainError
from apps.core.models import Role

from . import serializers as s
from . import services
from .models import CostCode, Project, WorkPackage

MGR = (Role.CONSTRUCTION_MANAGER, Role.PROJECT_MANAGER)
SITE = MGR + (Role.SITE_ENGINEER,)
FIN = (Role.ACCOUNTANT, Role.FINANCE_MANAGER)


def _d(v, default=None):
    try:
        return date.fromisoformat(v) if v else default
    except ValueError:
        raise DomainError("Dates must be written YYYY-MM-DD.")


def _need(d, k):
    v = _d(d.get(k))
    if v is None:
        raise DomainError(f"{k.replace('_', ' ').capitalize()} is required.")
    return v


class CostCodeViewSet(OrgScopedViewSet):
    """The company's own cost codes / work breakdown structure."""
    queryset = CostCode.objects.all()
    serializer_class = s.CostCodeSerializer
    module_key = "construction"
    write_roles = MGR + FIN
    filterset_fields = ["category", "is_active"]
    search_fields = ["code", "name"]


class ProjectViewSet(OrgScopedViewSet):
    queryset = Project.objects.select_related("property", "building").prefetch_related("costs")
    serializer_class = s.ProjectSerializer
    module_key = "construction"
    write_roles = MGR
    action_roles = {"pay_cost": FIN, "release_retention": FIN, "revise_budget": MGR + FIN, "cancel": MGR, "start": MGR, "cost": SITE + FIN, "progress": SITE, "complete": MGR, "capitalize": FIN,
                    "handover": MGR + (Role.PROPERTY_MANAGER, Role.MALL_MANAGER),
                    "add_package": MGR, "update_package": MGR, "update_milestone": MGR, "package_progress": SITE, "add_milestone": MGR, "achieve_milestone": MGR,
                    "allocate": MGR + FIN, "etc": MGR, "review_capitalization": FIN, "costing": MGR + FIN + SITE}
    filterset_fields = ["status", "property", "kind"]
    search_fields = ["code", "name"]

    def update(self, request, *a, **k):
        p = self.get_object()
        if p.status in ("capitalized", "cancelled"):
            raise DomainError("This project is closed.")
        sd, ed = request.data.get("start_date", p.start_date), request.data.get("planned_end", p.planned_end)
        if sd and ed and str(ed) < str(sd):
            raise DomainError("The planned end date cannot be before the start date.")
        if "budget" in request.data and str(request.data["budget"]) != str(p.budget) and float(request.data["budget"]) != float(p.budget):
            raise DomainError("Use 'Revise budget' (with a reason) to change the budget.")
        return super().update(request, *a, **k)

    def destroy(self, request, *a, **k):
        p = self.get_object()
        if p.costs.exists() or p.status != "planned":
            raise DomainError("Only planned projects without costs can be deleted.")
        return super().destroy(request, *a, **k)

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        return Response(self.get_serializer(services.start_project(self.get_object(), request.user)).data)

    @action(detail=True, methods=["get", "post"])
    def cost(self, request, pk=None):
        p = self.get_object()
        if request.method == "GET":
            return Response(s.CostSerializer(p.costs.all(), many=True).data)
        d = request.data
        org = request.user.organization
        code = CostCode.objects.filter(organization=org, pk=d["cost_code"]).first() if d.get("cost_code") else None
        wp = WorkPackage.objects.filter(organization=org, pk=d["work_package"]).first() if d.get("work_package") else None
        cc = CostCenter.objects.filter(organization=org, pk=d["cost_center"]).first() if d.get("cost_center") else None
        if (d.get("cost_code") and code is None) or (d.get("work_package") and wp is None) or (d.get("cost_center") and cc is None):
            raise DomainError("Invalid cost code, phase or cost centre.")
        c = services.record_cost(p, _d(d.get("date"), date.today()), d.get("description", ""), d.get("amount", 0),
                                 d.get("category") or None, d.get("retention_percent", 0), bool(d["capitalizable"]) if "capitalizable" in d else None,
                                 d.get("supplier", ""), d.get("settled_by", "payable"), request.user, cost_code=code, work_package=wp, cost_center=cc)
        return Response(s.CostSerializer(c).data, status=201)

    @action(detail=True, methods=["get", "post"])
    def progress(self, request, pk=None):
        p = self.get_object()
        if request.method == "GET":
            return Response(s.ProgressSerializer(p.progress.all(), many=True).data)
        d = request.data
        pu = services.record_progress(p, _d(d.get("date"), date.today()), int(d.get("percent", -1)), d.get("note", ""), request.user)
        return Response(s.ProgressSerializer(pu).data, status=201)

    @action(detail=True, methods=["get"])
    def timeline(self, request, pk=None):
        return Response(services.timeline(self.get_object()))

    @action(detail=True, methods=["post"], url_path="add-package")
    def add_package(self, request, pk=None):
        d = request.data
        w = services.add_package(self.get_object(), d.get("name", ""), _need(d, "start_date"), _need(d, "end_date"), d.get("contractor", ""), request.user)
        return Response({"id": w.id}, status=201)

    @action(detail=True, methods=["post"], url_path="update-package")
    def update_package(self, request, pk=None):
        d = request.data
        w = services.update_package(self.get_object(), d.get("package"), d.get("name", ""), _need(d, "start_date"), _need(d, "end_date"), d.get("contractor", ""), request.user)
        return Response({"id": w.id})

    @action(detail=True, methods=["post"], url_path="update-milestone")
    def update_milestone(self, request, pk=None):
        d = request.data
        m = services.update_milestone(self.get_object(), d.get("milestone"), d.get("name", ""), _need(d, "due_date"), request.user)
        return Response({"id": m.id})

    @action(detail=True, methods=["post"], url_path="package-progress")
    def package_progress(self, request, pk=None):
        d = request.data
        w = services.set_package_progress(self.get_object(), d.get("package"), d.get("percent", -1), request.user)
        return Response({"id": w.id, "percent": w.percent_complete})

    @action(detail=True, methods=["post"], url_path="add-milestone")
    def add_milestone(self, request, pk=None):
        d = request.data
        m = services.add_milestone(self.get_object(), d.get("name", ""), _need(d, "due_date"), request.user)
        return Response({"id": m.id}, status=201)

    @action(detail=True, methods=["post"], url_path="achieve-milestone")
    def achieve_milestone(self, request, pk=None):
        d = request.data
        m = services.achieve_milestone(self.get_object(), d.get("milestone"), _d(d.get("date"), date.today()), request.user)
        return Response({"id": m.id, "achieved_on": m.achieved_on})

    def _cost(self, project, pk):
        c = project.costs.filter(pk=pk).first()
        if c is None:
            raise DomainError("Unknown cost entry for this project.")
        return c

    @action(detail=True, methods=["post"], url_path="pay-cost")
    def pay_cost(self, request, pk=None):
        d = request.data
        c = services.pay_cost(self._cost(self.get_object(), d.get("cost")), d.get("amount", 0), d.get("method", "bank_transfer"),
                              _d(d.get("date"), date.today()), d.get("reference", ""), request.user)
        return Response(s.CostSerializer(c).data)

    @action(detail=True, methods=["post"], url_path="release-retention")
    def release_retention(self, request, pk=None):
        d = request.data
        c = services.release_retention(self._cost(self.get_object(), d.get("cost")), d.get("amount", 0), d.get("method", "bank_transfer"),
                                       _d(d.get("date"), date.today()), d.get("reference", ""), request.user)
        return Response(s.CostSerializer(c).data)

    @action(detail=True, methods=["post"], url_path="revise-budget")
    def revise_budget(self, request, pk=None):
        return Response(self.get_serializer(services.revise_budget(self.get_object(), request.data.get("budget", 0), request.data.get("reason", ""), request.user)).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return Response(self.get_serializer(services.cancel_project(self.get_object(), request.data.get("reason", ""), request.user)).data)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        return Response(self.get_serializer(services.complete_project(self.get_object(), request.user)).data)

    @action(detail=True, methods=["post"])
    def capitalize(self, request, pk=None):
        return Response(self.get_serializer(services.capitalize(self.get_object(), _d(request.data.get("date"), date.today()), request.user,
                                                                request.data.get("allocations") or None)).data)

    @action(detail=True, methods=["post"], url_path="review-capitalization")
    def review_capitalization(self, request, pk=None):
        return Response(self.get_serializer(services.review_capitalization(self.get_object(), request.user)).data)

    @action(detail=True, methods=["get"])
    def costing(self, request, pk=None):
        return Response(services.costing_report(self.get_object()))

    @action(detail=True, methods=["post"])
    def etc(self, request, pk=None):
        return Response(self.get_serializer(services.set_estimate_to_complete(self.get_object(), request.data.get("amount"), request.user)).data)

    @action(detail=True, methods=["post"])
    def allocate(self, request, pk=None):
        d = request.data
        c = services.allocate_cost(self._cost(self.get_object(), d.get("cost")), d.get("allocations") or [], d.get("method", "direct"), request.user)
        return Response(s.CostSerializer(c).data)

    @action(detail=True, methods=["post"])
    def handover(self, request, pk=None):
        d = request.data
        f = services.handover_floor(self.get_object(), int(d["level"]), d.get("name", ""), d.get("usage", "retail"), d.get("units", []), request.user)
        return Response({"floor": f.id, "level": f.level, "units": f.units.count()}, status=201)
