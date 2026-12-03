"""Dashboard insights and notifications. Everything is computed live from posted records; nothing is stored or invented.
GET /api/v1/dashboard/insights/?property=<id>&start=YYYY-MM-DD&end=YYYY-MM-DD
GET /api/v1/notifications/            (alerts derived from current data: no event log, no per-user read state on the server)"""
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .dashboard import _licensed, readable_modules
from .exceptions import DomainError
from .permissions import OrgRolePermission

ZERO = Decimal("0")


def _d(v, default):
    try:
        return date.fromisoformat(v) if v else default
    except ValueError:
        raise DomainError("Dates must be written YYYY-MM-DD.")


def _months(start, end, cap=24):
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month) and len(out) < cap:
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _prop(request, org):
    pid = request.query_params.get("property")
    if not pid:
        return None
    from apps.properties.models import Property
    p = Property.objects.filter(organization=org, pk=pid).first() if str(pid).isdigit() else None
    if p is None:
        raise DomainError("Unknown property.")
    return p


def _building(request, org):
    bid = request.query_params.get("building")
    if not bid:
        return None
    from apps.properties.models import Building
    b = Building.objects.filter(organization=org, pk=bid).first() if str(bid).isdigit() else None
    if b is None:
        raise DomainError("Unknown building.")
    return b


class InsightsView(APIView):
    permission_classes = [IsAuthenticated, OrgRolePermission]

    def get(self, request):
        org = request.user.organization
        today = date.today()
        end = _d(request.query_params.get("end"), today)
        start = _d(request.query_params.get("start"), date(end.year, 1, 1))
        if start > end:
            raise DomainError("The start date cannot be after the end date.")
        prop = _prop(request, org)
        pid = prop.id if prop else None
        bld = _building(request, org)
        bid = bld.id if bld else None
        mods = readable_modules(request.user, org)
        out = {"period": {"start": start, "end": end}, "property": pid, "building": bid, "currency": org.default_currency}

        if "properties" in mods:
            from apps.properties.models import Building, Property, Unit
            units = Unit.objects.filter(organization=org)
            if pid:
                units = units.filter(floor__building__property_id=pid)
            if bid:
                units = units.filter(floor__building_id=bid)
            out["occupancy"] = dict(units.values_list("status").annotate(n=Count("id")))
            rows = []
            for p in Property.objects.filter(organization=org).order_by("name"):
                st = dict(Unit.objects.filter(organization=org, floor__building__property=p).values_list("status").annotate(n=Count("id")))
                tot = sum(st.values())
                rentable = tot - st.get("under_construction", 0) - st.get("closed", 0)
                row = {"id": p.id, "name": p.name, "units": tot, "occupied": st.get("occupied", 0), "vacant": st.get("available", 0),
                       "occupancy_rate": round(st.get("occupied", 0) * 100 / rentable, 1) if rentable else 0}
                if "accounting" in mods:
                    from apps.accounting import services as acc
                    r = acc.income_statement(org, start, end, p.id)
                    row.update(revenue=r["total_revenue"], expenses=r["total_expenses"], net=r["net_income"])
                rows.append(row)
            out["by_property"] = rows
            brows = []
            for b in Building.objects.filter(organization=org).order_by("name"):
                st = dict(Unit.objects.filter(organization=org, floor__building=b).values_list("status").annotate(n=Count("id")))
                tot = sum(st.values())
                rentable = tot - st.get("under_construction", 0) - st.get("closed", 0)
                row = {"id": b.id, "name": b.name, "units": tot, "occupied": st.get("occupied", 0), "vacant": st.get("available", 0),
                       "occupancy_rate": round(st.get("occupied", 0) * 100 / rentable, 1) if rentable else 0}
                if "accounting" in mods:
                    from apps.accounting import services as acc
                    r = acc.income_statement(org, start, end, None, b.id)
                    row.update(revenue=r["total_revenue"], expenses=r["total_expenses"], net=r["net_income"])
                brows.append(row)
            out["by_building"] = brows

        if "accounting" in mods:
            from apps.accounting import services as acc
            r = acc.income_statement(org, start, end, pid, bid)
            out["profit"] = {"revenue": r["total_revenue"], "expenses": r["total_expenses"], "net": r["net_income"]}
            ex = sorted(r["expenses"], key=lambda x: -x["amount"])
            top, rest = ex[:7], ex[7:]
            out["expense_mix"] = [{"name": e["name"], "amount": e["amount"]} for e in top if e["amount"] > 0] + (
                [{"name": "Other", "amount": sum((e["amount"] for e in rest), ZERO)}] if rest and sum((e["amount"] for e in rest), ZERO) > 0 else [])

        if "billing" in mods:
            from apps.billing.models import Invoice
            base = Invoice.objects.filter(organization=org, kind="invoice")
            if pid:
                base = base.filter(lease__unit__floor__building__property_id=pid)
            if bid:
                base = base.filter(lease__unit__floor__building_id=bid)
            trend = []
            for y, m in _months(start, end):
                a = base.filter(issue_date__year=y, issue_date__month=m).aggregate(t=Sum("total"), p=Sum("amount_paid"))
                trend.append({"month": f"{y}-{m:02d}", "billed": a["t"] or ZERO, "collected": a["p"] or ZERO})
            out["collection_trend"] = trend
            inper = base.filter(issue_date__gte=start, issue_date__lte=end).aggregate(t=Sum("total"), p=Sum("amount_paid"))
            billed, coll = inper["t"] or ZERO, inper["p"] or ZERO
            op = base.filter(status="open")
            outstanding = sum((i.total - i.amount_paid for i in op), ZERO)
            overdue = sum((i.total - i.amount_paid for i in op if i.due_date < today), ZERO)
            this_month = base.filter(issue_date__year=today.year, issue_date__month=today.month).aggregate(t=Sum("total"))["t"] or ZERO
            out["receivables"] = {"billed": billed, "collected": coll, "collection_rate": round(float(coll * 100 / billed), 1) if billed else None,
                                  "outstanding": outstanding, "overdue": overdue, "billed_this_month": this_month}

        if "leasing" in mods:
            from apps.leasing.models import Lease, Tenant
            ls = Lease.objects.filter(organization=org, status="active", end_date__lte=today + timedelta(days=90)).select_related("tenant", "unit__floor__building")
            if pid:
                ls = ls.filter(unit__floor__building__property_id=pid)
            out["expiring_leases"] = [{"id": l.id, "tenant": str(l.tenant), "unit": f"{l.unit.floor.building.code}-{l.unit.code}", "end_date": l.end_date,
                                       "days": (l.end_date - today).days, "monthly_rent": l.monthly_rent} for l in ls.order_by("end_date")[:8]]
            out["approvals"] = {"tenants_pending": Tenant.objects.filter(organization=org, status="pending").count(),
                                "leases_draft": Lease.objects.filter(organization=org, status="draft").count()}
        if "procurement" in mods:
            from apps.procurement.models import PurchaseOrder
            out.setdefault("approvals", {})["orders_draft"] = PurchaseOrder.objects.filter(organization=org, status="draft").count()
        if "maintenance" in mods:
            from apps.maintenance.models import WorkOrder
            w = WorkOrder.objects.filter(organization=org, status__in=["open", "assigned", "in_progress"])
            if pid:
                w = w.filter(property_id=pid)
            order = {"urgent": 0, "high": 1, "medium": 2, "low": 3}
            items = sorted(w[:200], key=lambda x: (order.get(x.priority, 9), x.id))[:6]
            out["tasks"] = [{"id": x.id, "number": x.number, "title": x.title, "priority": x.priority, "status": x.status} for x in items]
        if "hotel" in mods:
            from apps.hotel.models import Reservation
            rs = Reservation.objects.filter(organization=org, status="reserved", check_in__gte=today, check_in__lte=today + timedelta(days=7)).select_related("guest", "room_type")
            if pid:
                rs = rs.filter(hotel__property_id=pid)
            out["upcoming_reservations"] = [{"id": r.id, "number": r.number, "guest": r.guest.full_name, "room_type": r.room_type.name, "check_in": r.check_in,
                                             "nights": r.nights} for r in rs.order_by("check_in")[:8]]
        if "construction" in mods:
            from apps.construction.models import Milestone, Project
            ms = Milestone.objects.filter(organization=org, achieved_on__isnull=True, project__status__in=["planned", "active"],
                                          due_date__lte=today + timedelta(days=60)).select_related("project")
            if pid:
                ms = ms.filter(project__property_id=pid)
            out["milestones"] = [{"id": m.id, "project": m.project.code, "project_id": m.project_id, "name": m.name, "due": m.due_date, "late": m.due_date < today}
                                 for m in ms.order_by("due_date")[:8]]
            ps = Project.objects.filter(organization=org, status="active")
            if pid:
                ps = ps.filter(property_id=pid)
            out["projects"] = [{"id": p.id, "code": p.code, "name": p.name, "percent": p.percent_complete, "planned_end": p.planned_end} for p in ps[:6]]
        return Response(out)


class NotificationsView(APIView):
    """Alerts derived from the data as it is now. An alert disappears when its cause is fixed."""
    permission_classes = [IsAuthenticated, OrgRolePermission]

    def get(self, request):
        org = request.user.organization
        today = date.today()
        mods = readable_modules(request.user, org)
        n = []

        def add(kind, sev, title, count, to, detail=""):
            if count:
                n.append({"id": kind, "severity": sev, "title": title, "count": count, "to": to, "detail": detail})
        if "billing" in mods:
            from apps.billing.models import Invoice
            od = Invoice.objects.filter(organization=org, kind="invoice", status="open", due_date__lt=today)
            tot = sum((i.total - i.amount_paid for i in od), ZERO)
            add("overdue_invoices", "high", "Overdue invoices", od.count(), "/receivables", f"{org.default_currency} {tot:,.2f} unpaid")
        if "leasing" in mods:
            from apps.leasing.models import Lease, Tenant
            add("leases_expiring", "medium", "Leases ending within 90 days", Lease.objects.filter(organization=org, status="active", end_date__lte=today + timedelta(days=90)).count(), "/leases")
            add("tenants_pending", "medium", "Tenants waiting for approval", Tenant.objects.filter(organization=org, status="pending").count(), "/tenants")
            add("leases_draft", "low", "Draft leases not yet activated", Lease.objects.filter(organization=org, status="draft").count(), "/leases")
        if "maintenance" in mods:
            from apps.maintenance.models import WorkOrder
            add("urgent_work", "high", "Urgent work orders", WorkOrder.objects.filter(organization=org, status__in=["open", "assigned", "in_progress"], priority="urgent").count(), "/maintenance")
        if "procurement" in mods:
            from apps.procurement import services as ps
            from apps.procurement.models import PurchaseOrder
            ag = ps.payables_aging(org, today)
            late = sum((ag["totals"][k] for k in ("1_30", "31_60", "61_90", "over_90")), ZERO)
            add("payables_overdue", "medium", "Overdue supplier bills", 1 if late > 0 else 0, "/procurement/bills", f"{org.default_currency} {late:,.2f}")
            add("orders_draft", "low", "Purchase orders waiting for approval", PurchaseOrder.objects.filter(organization=org, status="draft").count(), "/procurement/orders")
        if "hotel" in mods:
            from apps.hotel.models import Reservation, Room
            add("rooms_dirty", "low", "Rooms waiting to be cleaned", Room.objects.filter(organization=org, status__in=["dirty", "cleaning"]).count(), "/hotel/housekeeping")
            add("arrivals_today", "info", "Hotel arrivals today", Reservation.objects.filter(organization=org, status="reserved", check_in=today).count(), "/hotel/frontdesk")
        if "construction" in mods:
            from apps.construction.models import Milestone
            add("milestones_late", "medium", "Overdue construction milestones", Milestone.objects.filter(organization=org, achieved_on__isnull=True, due_date__lt=today,
                                                                                                         project__status__in=["planned", "active"]).count(), "/construction")
        return Response({"items": n, "total": sum(i["count"] for i in n)})
