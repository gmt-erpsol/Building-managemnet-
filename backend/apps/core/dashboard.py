from datetime import timedelta
from datetime import date

from django.db.models import Count
from rest_framework.response import Response
from rest_framework.views import APIView

from rest_framework.permissions import IsAuthenticated

from .models import ModuleEntitlement
from .permissions import FINANCE_READ, ModuleLicensed, OrgRolePermission, can_read, role_levels


def _licensed(org):
    today = date.today()
    return {e.module for e in ModuleEntitlement.objects.filter(organization=org, enabled=True)
            if e.valid_until is None or e.valid_until >= today}


def readable_modules(user, org):
    """Licensed modules this user may read. Finance figures (income, cash, journals) need a finance/management/audit role."""
    levels = role_levels(user)
    return {m for m in _licensed(org) if can_read(user, m, FINANCE_READ if m == "accounting" else None, levels)}


class DashboardSummary(APIView):
    """Executive summary. Every figure is computed from live database records and shown only to roles allowed to read it."""
    permission_classes = [IsAuthenticated, OrgRolePermission]      # portal logins (tenants, guests) are refused

    def get(self, request):
        org = request.user.organization
        if org is None:
            return Response({"modules": []})
        mods = readable_modules(request.user, org)
        out = {"modules": sorted(mods), "organization": org.name, "currency": org.default_currency}
        today = date.today()
        if "properties" in mods:
            from apps.properties.models import Building, Floor, Property, Unit
            by_status = dict(Unit.objects.filter(organization=org).values_list("status").annotate(n=Count("id")))
            total = sum(by_status.values())
            rentable = total - by_status.get("under_construction", 0) - by_status.get("closed", 0)
            occupied = by_status.get("occupied", 0)
            out["property"] = {
                "properties": Property.objects.filter(organization=org).count(),
                "malls": Property.objects.filter(organization=org, kind="mall").count(),
                "buildings": Building.objects.filter(organization=org).count(),
                "floors": Floor.objects.filter(organization=org).count(),
                "units": total, "occupied": occupied, "vacant": by_status.get("available", 0),
                "occupancy_rate": round(occupied * 100 / rentable, 1) if rentable else 0,
                "units_by_status": by_status,
                "floors_by_usage": dict(Floor.objects.filter(organization=org).values_list("intended_usage").annotate(n=Count("id"))),
            }
        if "leasing" in mods:
            from datetime import timedelta
            from apps.leasing.models import Lease, Tenant
            soon = today + timedelta(days=90)
            out["leasing"] = {
                "tenants": Tenant.objects.filter(organization=org, status="approved").count(),
                "pending_tenants": Tenant.objects.filter(organization=org, status="pending").count(),
                "active_leases": Lease.objects.filter(organization=org, status="active").count(),
                "expiring_90_days": Lease.objects.filter(organization=org, status="active", end_date__lte=soon).count(),
            }
        if "billing" in mods:
            from apps.billing import services as bill
            out["billing"] = bill.receivables_summary(org, today)
        if "accounting" in mods:
            from apps.accounting import services as acc
            from apps.accounting.models import JournalEntry
            ytd = acc.income_statement(org, date(today.year, 1, 1), today)
            recent = JournalEntry.objects.filter(organization=org, status__in=["posted", "reversed"]).order_by("-date", "-id")[:6]
            out["finance"] = {
                "year": today.year, "revenue_ytd": ytd["total_revenue"], "expenses_ytd": ytd["total_expenses"],
                "net_income_ytd": ytd["net_income"], "cash_position": acc.cash_position(org),
                "monthly": acc.monthly_pl(org, today.year),
                "recent_journals": [{"id": j.id, "number": j.number, "date": j.date, "memo": j.memo, "status": j.status} for j in recent],
            }
        if "hotel" in mods:
            from apps.hotel import services as hs
            from apps.hotel.models import Hotel, Reservation, Room
            rooms = Room.objects.filter(organization=org)
            h = Hotel.objects.filter(organization=org).first()
            month = hs.stats(h, today.replace(day=1), today) if h else None
            out["hotel"] = {
                "rooms": rooms.count(), "occupied": rooms.filter(occupied=True).count(),
                "available": rooms.filter(occupied=False, status__in=["available", "inspected"]).count(),
                "dirty": rooms.filter(status__in=["dirty", "cleaning"]).count(),
                "arrivals_today": Reservation.objects.filter(organization=org, status="reserved", check_in=today).count(),
                "departures_today": Reservation.objects.filter(organization=org, status="checked_in", check_out=today).count(),
                "adr_mtd": month["adr"] if month else 0, "revpar_mtd": month["revpar"] if month else 0,
                "occupancy_mtd": month["occupancy_percent"] if month else 0,
                "room_revenue_mtd": month["room_revenue"] if month else 0,
            }
        if "maintenance" in mods:
            from apps.maintenance.models import WorkOrder
            wos = WorkOrder.objects.filter(organization=org)
            out["maintenance"] = {"open": wos.filter(status__in=["open", "assigned", "in_progress"]).count(),
                                  "urgent": wos.filter(status__in=["open", "assigned", "in_progress"], priority="urgent").count(),
                                  "completed_30d": wos.filter(status__in=["completed", "closed"], completed_at__date__gte=today - timedelta(days=30)).count()}
        if "construction" in mods:
            from apps.construction.models import Project
            from apps.construction import services as cs
            act = Project.objects.filter(organization=org, status="active")
            out["construction"] = {"active": act.count(), "budget": sum((p.budget for p in act), 0),
                                   "spent": sum((cs.spent(p) for p in act), 0)}
        if "procurement" in mods:
            from apps.procurement import services as ps
            from apps.procurement.models import PurchaseOrder
            ag = ps.payables_aging(org, today)
            out["procurement"] = {"payables": ag["totals"]["total"], "payables_overdue": sum((ag["totals"][k] for k in ("1_30", "31_60", "61_90", "over_90")), 0),
                                  "orders_open": PurchaseOrder.objects.filter(organization=org, status__in=["draft", "approved", "part_received"]).count(),
                                  "stock_value": ps.stock_valuation(org)["total_value"]}
        return Response(out)
