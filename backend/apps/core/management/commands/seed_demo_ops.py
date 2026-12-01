"""DEMO data for utilities, maintenance, construction, procurement, SMS, penalties and portals - created through the real services."""
import calendar
from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand

from apps.assets import services as assets
from apps.billing import services as bill
from apps.billing.models import PenaltyPolicy
from apps.construction import services as cs
from apps.construction.models import Project
from apps.core.models import Organization, Role, User
from apps.hotel.models import Guest
from apps.leasing.models import Lease
from apps.maintenance import services as ms
from apps.maintenance.models import PreventiveTask
from apps.portals import services as portals
from apps.procurement import services as ps
from apps.procurement.models import StockItem, Supplier
from apps.properties.models import Building, Property, Unit
from apps.sms import services as sms
from apps.utilities import services as us
from apps.utilities.models import Meter, ServiceChargePool

PW = "DemoPass-12345"


def month_ends(year, upto):
    out = []
    for m in range(1, 13):
        d = date(year, m, calendar.monthrange(year, m)[1])
        if d < upto:
            out.append(d)
    return out


class Command(BaseCommand):
    help = "DEMO operations data (idempotent)."

    def handle(self, *a, **o):
        org = o.get("org") or Organization.objects.filter(slug="demo").first()
        if not org or Supplier.objects.filter(organization=org).exists():
            return
        un = (lambda n: n) if org.slug == "demo" else (lambda n: f"{n}.{org.slug}")   # usernames are unique across companies
        today = date.today()
        prop = Property.objects.filter(organization=org).first()
        bld = Building.objects.filter(property=prop).first()
        mk = lambda name, role: User.objects.create_user(un(name), password=PW, organization=org, role=role)
        finance, buyer = mk("finance", Role.FINANCE_MANAGER), mk("buyer", Role.PROCUREMENT_OFFICER)
        tech, store = mk("tech", Role.MAINTENANCE_TECHNICIAN), mk("store", Role.STOREKEEPER)
        mk("leasing", Role.LEASING_OFFICER), mk("reception", Role.RECEPTIONIST)
        admin = o.get("actor") or User.objects.filter(organization=org, role=Role.COMPANY_ADMIN).order_by("id").first()
        ends = month_ends(today.year, today)

        # ---- utilities: meters on the first eight active ground-floor leases, monthly readings, recovery invoices
        leases = list(Lease.objects.filter(organization=org, status="active", unit__floor__level=0).select_related("unit").order_by("id")[:8])
        for i, l in enumerate(leases):
            m = Meter.objects.create(organization=org, property=prop, unit=l.unit, code=f"EL-{l.unit.code}", kind="electricity", uom="kWh", rate_per_unit=Decimal("4.5"))
            reading = Decimal(1000 + i * 37)
            for k, d in enumerate(ends):
                if d < l.start_date:
                    continue
                reading += Decimal(180 + ((i * 13 + k * 29) % 140))
                us.record_reading(m, d, reading, admin)
        Meter.objects.create(organization=org, property=prop, code="EL-MAIN", kind="electricity", uom="kWh", rate_per_unit=Decimal("0"))
        if ends:
            last = ends[-1]
            pool = ServiceChargePool.objects.create(organization=org, property=prop, name=f"Security & cleaning {last:%B}",
                                                    period_start=last.replace(day=1), period_end=last, total_cost=Decimal("96000"), method="area")
            us.allocate_pool(pool, admin)
            us.bill_recoveries(org, min(today, last + timedelta(days=5)), admin)

        # ---- maintenance
        units = list(Unit.objects.filter(organization=org, floor__level=0)[:6])
        specs = [("Escalator 2 noise", "lift", "high", False), ("Water leak in G03", "plumbing", "urgent", True), ("Lobby lights flicker", "electrical", "normal", False),
                 ("AC not cooling - F02", "hvac", "high", False), ("Broken floor tile", "structural", "low", False), ("Generator service", "electrical", "normal", True)]
        for i, (title, cat, pr, done) in enumerate(specs):
            wo = ms.create_work_order(org=org, property=prop, unit=units[i % len(units)], title=title, category=cat, priority=pr, user=admin)
            if i % 2 == 0:
                ms.assign(wo, tech, admin)
            if done or i == 3:
                ms.start(wo, tech)
            if done:
                ms.complete(wo, Decimal("350") * (i + 1), Decimal("120") * (i + 1), "Repaired", ends[-1] if ends else today, tech)
        PreventiveTask.objects.create(organization=org, property=prop, title="Quarterly lift inspection", category="lift", every_days=90, next_due=today - timedelta(days=3))
        ms.generate_preventive(org, today, admin)

        # ---- construction: 3rd-floor expansion in progress
        if bld:
            p = Project.objects.create(organization=org, code="EXP-3F", name="Third floor expansion (demo)", property=prop, building=bld,
                                       kind="vertical_expansion", budget=Decimal("6000000"), start_date=date(today.year, 1, 15))
            cs.start_project(p, admin)
            cs.record_cost(p, ends[0] if ends else today, "Structural design & permits", Decimal("350000"), "professional", user=admin, settled_by="bank")
            cs.record_cost(p, ends[min(1, len(ends) - 1)] if ends else today, "Steel frame - contractor stage 1", Decimal("1200000"), "contractor", retention_percent=10, user=admin)
            cs.record_progress(p, ends[-1] if ends else today, 35, "Frame erected to level 3", admin)
            for nm, a, b, pc, who in [("Design & permits", -120, -75, 100, "Alem Consultants"), ("Steel frame", -70, 15, 60, "Habesha Steel Works"), ("Slab & roofing", 10, 70, 0, "Habesha Steel Works"),
                                      ("Fit-out & finishes", 60, 140, 0, "Nile Interiors")]:
                wp = cs.add_package(p, nm, today + timedelta(days=a), today + timedelta(days=b), who, admin)
                if pc:
                    cs.set_package_progress(p, wp.id, pc, admin)
            for nm, off in [("Permit approved", -76), ("Frame complete", 10), ("Roof on", 70), ("Handover", 150)]:
                m = cs.add_milestone(p, nm, today + timedelta(days=off), admin)
                if off < 0:
                    cs.achieve_milestone(p, m.id, today + timedelta(days=off), admin)

        # ---- procurement
        sup = [Supplier.objects.create(organization=org, name=n, phone=ph) for n, ph in
               [("Addis Hardware PLC", "0911000111"), ("Habesha Electrical Supply", "0911000222"), ("Blue Nile Cleaning Services", "0911000333")]]
        items = {c: StockItem.objects.create(organization=org, code=c, name=n, uom=u, reorder_level=r) for c, n, u, r in
                 [("BULB-LED", "LED bulb 12W", "pcs", 20), ("PAINT-W", "White paint 20L", "drum", 5), ("PIPE-PVC", "PVC pipe 2in", "m", 50)]}
        base = ends[-1] if ends else today
        po = ps.create_po(org=org, supplier=sup[0], date=base, user=buyer, property=prop, lines=[
            {"item": items["BULB-LED"], "qty": 200, "unit_price": "85"}, {"item": items["PAINT-W"], "qty": 12, "unit_price": "3400"},
            {"item": items["PIPE-PVC"], "qty": 120, "unit_price": "140"}])
        ps.approve_po(po, finance)
        ps.receive(po, [{"line": l, "qty": l.qty} for l in po.lines.all()], base, store)
        bill_ = ps.create_bill(org=org, supplier=sup[0], date=base, due_date=base + timedelta(days=30), amount=po.total, po=po, supplier_ref="AH-2291", user=finance)
        half = (bill_.amount / 2).quantize(Decimal("0.01"))
        ps.pay_bill(bill_, half, "bank_transfer", base, reference="FT-DEMO-1", user=finance, withholding=(half * Decimal("0.02")).quantize(Decimal("0.01")))  # demo: 2% withheld (confirm real rate with your tax advisor)
        ps.issue_stock(items["BULB-LED"], 40, base, "Mall corridor lights", property=prop, user=store)
        ps.create_bill(org=org, supplier=sup[1], date=base, due_date=base + timedelta(days=15), amount=48500, input_vat=Decimal("6326.09"), expense_key="utilities_expense", supplier_ref="EEU-77412", memo="Electricity - main meter")
        ps.create_po(org=org, supplier=sup[2], date=today, user=buyer, lines=[{"description": "Deep cleaning, ground floor", "qty": 1, "unit_price": 25000}])

        # ---- fixed asset (opening) with depreciation booked to last month end
        assets.register_asset(org, "GEN-1", "Standby generator", Decimal("1200000"), 120, date(today.year - 2, 1, 1), salvage_value=Decimal("120000"), property=prop,
                              category="plant", opening=True, depreciated_through=ends[-2] if len(ends) >= 2 else base, user=finance)
        assets.run_depreciation(org, base, finance)

        # ---- penalties, reminders, portal logins
        PenaltyPolicy.objects.create(organization=org, name="DEMO late fee (configure per contract)", grace_days=5, percent_per_period=Decimal("2"),
                                     period_days=30, cap_percent=Decimal("10"), effective_from=date(today.year, 1, 1))
        bill.assess_penalties(org, today, finance)
        for t in {l.tenant for l in leases[:3]}:
            if not t.phone:
                t.phone = "0911555" + f"{t.pk:03d}"
                t.save(update_fields=["phone"])
        sms.send_rent_reminders(org, today, 3, admin)
        portals.create_account(org, un("tenant1"), PW, tenant=leases[0].tenant, staff=admin)
        g = Guest.objects.filter(organization=org).first()
        if g:
            portals.create_account(org, un("guest1"), PW, guest=g, staff=admin)
        self.stdout.write(self.style.SUCCESS("Demo operations data created. Extra logins (password DemoPass-12345): finance, buyer, tech, store, leasing, reception, tenant1, guest1"))
