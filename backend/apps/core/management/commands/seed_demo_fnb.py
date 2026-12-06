"""DEMO data for cafes, restaurants and requests: three outlets (company cafe, company restaurant, tenant-run coffee house with its lease annex and declared sales),
menus, recipes with stock, tables, ten days of paid orders in shifts, live orders on the kitchen screen, and sample requests in every state.
Created through the real services, so the sales, receipts, stock use and accounting entries are the ones the program really makes. Idempotent."""
import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.core.exceptions import DomainError
from apps.core.models import Organization, Role, User

D = Decimal
STOCK = [  # code, name, uom, unit cost, opening qty, reorder level
    ("TEFF", "Teff flour", "kg", 90, 200, 40), ("COFB", "Coffee beans", "kg", 600, 40, 10), ("MILK", "Milk", "l", 55, 80, 20), ("BEEF", "Beef", "kg", 520, 60, 15),
    ("CHKN", "Chicken", "kg", 300, 50, 12), ("EGGS", "Eggs", "pcs", 9, 300, 290), ("BERB", "Berbere spice", "kg", 450, 10, 3), ("SUGR", "Sugar", "kg", 85, 50, 10),
    ("OIL", "Cooking oil", "l", 180, 40, 10), ("FLRB", "Wheat flour", "kg", 70, 100, 25)]
CAFE = [("Hot drinks", "bar", [("Buna (Ethiopian coffee)", 40, [("COFB", ".02"), ("SUGR", ".01")]), ("Macchiato", 60, [("COFB", ".018"), ("MILK", ".1")]),
                               ("Cappuccino", 80, [("COFB", ".018"), ("MILK", ".2")]), ("Shai (tea)", 30, [("SUGR", ".01")])]),
        ("Cold drinks", "bar", [("Fresh juice (Spris)", 90, []), ("Mineral water", 35, []), ("Iced coffee", 95, [("COFB", ".02"), ("MILK", ".15")])]),
        ("Breakfast", "kitchen", [("Firfir", 180, [("TEFF", ".15"), ("BERB", ".01"), ("OIL", ".02")]), ("Ful", 150, [("OIL", ".02")]), ("Omelette", 140, [("EGGS", "3"), ("OIL", ".02")]),
                                  ("Chechebsa", 160, [("FLRB", ".15"), ("BERB", ".005")])]),
        ("Bakery", "kitchen", [("Chocolate cake slice", 120, [("FLRB", ".06"), ("EGGS", "1"), ("SUGR", ".03")]), ("Croissant", 70, [("FLRB", ".08")])])]
RESTO = [("Mains", "kitchen", [("Doro wat with injera", 380, [("CHKN", ".35"), ("BERB", ".03"), ("EGGS", "1"), ("TEFF", ".2")]), ("Kitfo", 420, [("BEEF", ".25"), ("TEFF", ".2")]),
                               ("Beef tibs", 400, [("BEEF", ".3"), ("OIL", ".03"), ("TEFF", ".2")]), ("Shiro", 220, [("BERB", ".03"), ("TEFF", ".2")]),
                               ("Pasta bolognese", 260, [("FLRB", ".15"), ("OIL", ".03")]), ("Beef burger", 300, [("BEEF", ".2"), ("FLRB", ".1")])]),
         ("Starters", "kitchen", [("Lentil soup", 120, []), ("Sambusa (3)", 90, [("FLRB", ".1"), ("OIL", ".03")])]),
         ("Drinks", "bar", [("St George beer", 70, []), ("House wine (glass)", 150, []), ("Soft drink", 40, []), ("Buna (Ethiopian coffee)", 40, [("COFB", ".02")])])]
TENANT = [("Drinks", "bar", [("Buna", 35, []), ("Macchiato", 55, []), ("Tea", 25, [])]), ("Snacks", "kitchen", [("Sambusa", 25, []), ("Cake slice", 90, []), ("Toast", 60, [])])]


class Command(BaseCommand):
    help = "DEMO cafe, restaurant and request data (idempotent; demo companies only)."

    def add_arguments(self, parser):
        parser.add_argument("--org", help="slug or name of the demo company (default: every company flagged as demo)")
        parser.add_argument("--force", action="store_true")
        parser.add_argument("--redo", action="store_true", help="remove the demo cafes and build them again")

    def handle(self, *a, **o):
        self.redo = bool(o.get("redo"))
        if o.get("org") and not hasattr(o["org"], "pk"):
            key = str(o["org"])
            found = Organization.objects.filter(slug__iexact=key) or Organization.objects.filter(name__iexact=key)
            if not found:
                self.stdout.write(self.style.ERROR(f"No company called '{key}'."))
                return
            if not found[0].is_demo and not o.get("force"):
                self.stdout.write(self.style.ERROR(f"'{found[0].name}' is not a demo company. Add --force to fill it anyway."))
                return
            orgs = [found[0]]
        elif o.get("org"):
            orgs = [o["org"]]
        else:
            orgs = list(Organization.objects.filter(is_demo=True)) or list(Organization.objects.filter(slug="demo"))
        for org in orgs:
            try:
                self.fill(org, o.get("actor"))
            except Exception as e:                      # demo data must never stop an install or an update
                self.stdout.write(self.style.WARNING(f"{org.name}: demo cafe data skipped ({type(e).__name__}: {e})"))

    # ------------------------------------------------------------------------------------------------------------------
    def fill(self, org, actor=None):
        from apps.fnb import services as fs
        from apps.fnb.models import DiningTable, LeaseFnbTerms, MenuCategory, MenuItem, Recipe, RecipeLine
        from apps.hotel.models import Outlet
        from apps.leasing.models import Lease
        from apps.procurement import inventory as inv
        from apps.procurement import services as ps
        from apps.procurement.models import StockItem, Warehouse
        from apps.properties.models import Building, Floor
        from apps.fnb.models import FnbOrder
        if Outlet.objects.filter(organization=org, code="DCAFE").exists():
            if FnbOrder.objects.filter(organization=org, outlet__code="DCAFE", status="paid").exists() and not self.redo:
                self.stdout.write(f"{org.name}: already has the demo cafe data, nothing to do.")
                return
            # an earlier run stopped half way: remove what it made and build it again
            from django.db import transaction
            try:
                with transaction.atomic():
                    Outlet.objects.filter(organization=org, code__in=["DCAFE", "DREST", "DTEN"]).delete()
            except Exception as e:
                self.stdout.write(self.style.WARNING(f"{org.name}: the half-made demo cafe data could not be removed ({type(e).__name__}). Use System administration -> Demo data -> Clear, then Generate."))
                return
        admin = actor or User.objects.filter(organization=org, role=Role.COMPANY_ADMIN).order_by("id").first() or User.objects.filter(organization=org).order_by("id").first()
        b = Building.objects.filter(organization=org, code="H").first() or Building.objects.filter(organization=org).first()
        if b is None:
            self.stdout.write(f"{org.name}: no building yet, demo cafe data skipped.")
            return
        floor = Floor.objects.filter(building=b).order_by("level").first()
        today = timezone.localdate()
        wh = inv.default_warehouse(org)
        # stock for recipes
        stock = {}
        for code, name, uom, cost, qty, reorder in STOCK:
            it, _ = StockItem.objects.get_or_create(organization=org, code=code, defaults=dict(name=name, uom=uom, reorder_level=D(reorder)))
            if it.qty_on_hand == 0:
                try:
                    ps.stock_in(it, D(qty), D(cost), today - timedelta(days=12), warehouse=wh)
                except DomainError:
                    pass
            stock[code] = it
        # outlets
        lease = Lease.objects.filter(organization=org, status="active").order_by("id").first()
        from apps.hotel.models import Hotel
        hotel = Hotel.objects.filter(organization=org).first()
        mk = lambda code, name, kind, **kw: Outlet.objects.create(organization=org, code=code, name=name, kind=kind, building=b, floor=floor, fnb_enabled=True,
                                                                   hotel=(hotel if kw.get('operator_type', 'owner') == 'owner' else None), **kw)
        cafe = mk("DCAFE", "Lobby Cafe", "cafe", warehouse=wh, opening_hours="06:30 - 22:00")
        resto = mk("DREST", "Rooftop Restaurant", "restaurant", warehouse=wh, service_charge_pct=D("10"), opening_hours="11:00 - 23:00")
        tenant = mk("DTEN", "Habesha Coffee House (tenant)", "cafe", operator_type="tenant", lease=lease, opening_hours="07:00 - 21:00") if lease else None
        menus = {}
        for outlet, spec, recipes in ((cafe, CAFE, True), (resto, RESTO, True), (tenant, TENANT, False)):
            if outlet is None:
                continue
            items = []
            for ci, (cname, station, its) in enumerate(spec):
                cat = MenuCategory.objects.create(organization=org, outlet=outlet, name=cname, station=station, sort=ci)
                for ii, (iname, price, rec) in enumerate(its):
                    mi = MenuItem.objects.create(organization=org, outlet=outlet, category=cat, name=iname, price=D(price), sort=ii, guest_orderable=(outlet.operator_type == "owner"))
                    if recipes and rec:
                        r = Recipe.objects.create(organization=org, item=mi)
                        for code, q in rec:
                            RecipeLine.objects.create(organization=org, recipe=r, stock_item=stock[code], qty=D(q))
                    items.append(mi)
            menus[outlet.pk] = items
            for n in range(1, 9):
                DiningTable.objects.create(organization=org, outlet=outlet, code=f"{'T' if outlet is cafe else 'R' if outlet is resto else 'C'}{n}", seats=2 if n <= 3 else 4)
        def tenant_part():
            # the tenant's agreement and declared sales
            if tenant is not None:
                terms = LeaseFnbTerms.objects.create(organization=org, outlet=tenant, permitted_use="Coffee, snacks and light meals", rent_model="greater", percent_rate=D("8"),
                                                     min_guarantee=D("15000"), reporting="monthly", licence_no="AA/FB/2026/0412", licence_expiry=today + timedelta(days=20),
                                                     insurance_expiry=today - timedelta(days=5), fitout_deposit=D("50000"), utilities_note="Tenant pays electricity and water by sub-meter",
                                                     software_fee=D("500"), revenue_share_pct=D("1"), data_owner="operator", termination_notice_days=60)
                m1 = today.replace(day=1)
                p_end = m1 - timedelta(days=1)
                p_start = p_end.replace(day=1)
                q_end = p_start - timedelta(days=1)
                q_start = q_end.replace(day=1)
                try:
                    older = fs.declare_sales(tenant, q_start, q_end, 380000, admin, "Demo")
                    older.status = "accepted"
                    older.save(update_fields=["status"])
                    try:
                        fs.invoice_declaration(older, admin, today)
                    except DomainError:
                        pass
                    fs.declare_sales(tenant, p_start, p_end, 295000, admin, "Demo")
                except DomainError:
                    pass
        self._safe('tenant_part', tenant_part)
        def sales_history():
            # ten days of sales, in shifts
            for outlet in (cafe, resto):
                self._safe("sales " + outlet.code, lambda outlet=outlet: self._history(fs, outlet, menus[outlet.pk], admin, today, org))
        self._safe('sales_history', sales_history)
        def live_orders():
            # live orders for the kitchen screen
            plan = ((cafe, [("T3", [0, 4, 7], "preparing"), ("T4", [1, 5], "ready"), ("T5", [8, 9], "new")]),
                    (resto, [("R2", [0, 1, 4], "preparing"), ("R3", [2, 6], "ready"), ("R4", [3, 7], "sent")]))
            for outlet, orders in plan:
                try:
                    if fs.current_shift(outlet) is None:
                        fs.open_shift(outlet, admin, 1000)
                except DomainError:
                    pass
                for tcode, picks, status in orders:
                    try:
                        t = DiningTable.objects.get(outlet=outlet, code=tcode)
                        od = fs.open_order(outlet, admin, "dine_in", t, guests=2)
                        for i in picks:
                            fs.add_line(od, menus[outlet.pk][i % len(menus[outlet.pk])], 1 + i % 2)
                        if status != "new":
                            fs.send_to_kitchen(od)
                            if status in ("preparing", "ready"):
                                for ln in od.lines.all():
                                    fs.set_line_status(ln, "preparing")
                                    if status == "ready":
                                        fs.set_line_status(ln, "ready")
                    except DomainError:
                        pass
        self._safe('live_orders', live_orders)
        def requests():
            if admin is not None:
                self._requests(org, admin, stock, wh)
        self._safe('requests', requests)
        self.stdout.write(self.style.SUCCESS("Demo cafe and restaurant data created: Lobby Cafe, Rooftop Restaurant, a tenant-run coffee house, menus, recipes, 10 days of sales, live orders and sample requests."))

    def _safe(self, label, fn):
        """One part of the demo data may fail without losing the others; the reason is printed so it can be fixed."""
        from django.db import transaction
        try:
            with transaction.atomic():
                fn()
        except Exception as e:
            import traceback
            self.stdout.write(self.style.WARNING(f"Demo cafe data: part '{label}' skipped ({type(e).__name__}: {e})"))
            self.stdout.write(traceback.format_exc(limit=4))

    # ------------------------------------------------------------------------------------------------------------------
    def _history(self, fs, outlet, items, admin, today, org):
        from apps.fnb.models import FnbOrder, OutletShift
        for back in range(10, 0, -1):
            day = today - timedelta(days=back)
            rnd = random.Random(outlet.pk * 1000 + back)
            try:
                sh = fs.open_shift(outlet, admin, 1000)
            except DomainError:
                continue
            made = []
            for n in range(rnd.randint(7, 14)):
                od = None
                try:
                    od = fs.open_order(outlet, admin, rnd.choice(["dine_in", "takeaway"]))
                    for _ in range(rnd.randint(1, 4)):
                        fs.add_line(od, rnd.choice(items), rnd.randint(1, 3))
                    tot = od.total
                    k = (n + back) % 6
                    tenders = ([{"method": "cash", "amount": tot}] if k in (0, 1, 5) else [{"method": "card", "amount": tot}] if k == 2 else [{"method": "mobile", "amount": tot}] if k == 3
                               else [{"method": "cash", "amount": (tot / 2).quantize(D("0.01"))}, {"method": "card", "amount": tot - (tot / 2).quantize(D("0.01"))}])
                    od = fs.pay(od, tenders, admin, tip=D(rnd.choice([0, 0, 10, 20, 50])), day=day)
                    when = timezone.make_aware(datetime.combine(day, time(8 + n % 12, (n * 7) % 60)))
                    FnbOrder.objects.filter(pk=od.pk).update(paid_at=when, shift=sh)
                    made.append(od)
                except DomainError:
                    try:
                        if od is not None:
                            fs.void_order(od, "Demo: not enough stock", admin)
                    except DomainError:
                        pass
                    continue
            try:
                exp = fs.shift_summary(sh)["expected_cash"]
                fs.close_shift(sh, D(exp) - D(rnd.choice([0, 0, 0, 5, 10, -5])), "", admin)
            except DomainError:
                continue
            OutletShift.objects.filter(pk=sh.pk).update(opened_at=timezone.make_aware(datetime.combine(day, time(7, 0))), closed_at=timezone.make_aware(datetime.combine(day, time(22, 0))))

    def _requests(self, org, admin, stock, wh):
        from apps.procurement.models import Supplier, Warehouse
        from apps.reqs import services as rs
        who = lambda role: User.objects.filter(organization=org, role=role).order_by("id").first() or admin
        store, hotel, recep, fin = who(Role.STOREKEEPER), who(Role.HOTEL_MANAGER), who(Role.RECEPTIONIST), who(Role.FINANCE_MANAGER)
        kitchen_store, _ = Warehouse.objects.get_or_create(organization=org, code="KITCHEN", defaults=dict(name="Kitchen store"))
        line = lambda code, q, p=0: {"item": stock[code].pk, "qty": q, "est_price": p}
        def step(fn):
            try:
                return fn() or True
            except DomainError as e:
                self.stdout.write(f"Demo request step skipped: {e}")
                return None
        far = date.today() + timedelta(days=5)
        today = date.today()
        from apps.reqs.models import Request as _Rq
        save = lambda who_, data: (_Rq.objects.filter(organization=org, title=data["title"]).first() or step(lambda: rs.save_request(org, who_, data)))
        send = lambda r, who_: r and step(lambda: rs.submit(r, who_))
        ok = lambda r, note="": r and step(lambda: rs.decide(r, admin, "approve", note))
        # 1 waiting for approval (purchase)
        r1 = save(store, {"kind": "purchase", "title": "Restock coffee beans and eggs", "department": "Stores", "needed_by": far, "lines": [line("COFB", 20, 600), line("EGGS", 300, 9)]})
        send(r1, store)
        # 2 approved, partly issued from the store (asked for more flour than is in the store)
        r2 = save(hotel, {"kind": "material", "title": "Flour and oil for the cafe kitchen", "department": "Cafe", "warehouse": wh.pk, "lines": [line("FLRB", 20), line("OIL", 5)]})
        send(r2, hotel)
        if ok(r2, "Approved") and step(lambda: rs.issue_from_store(r2, admin, today)):
            pass
        # 3 service request waiting
        r3 = save(recep, {"kind": "service", "title": "Leaking tap in the restaurant kitchen", "department": "Restaurant", "justification": "Water on the floor near the stove."})
        send(r3, recep)
        # 4 transfer, fully done
        r4 = save(store, {"kind": "transfer", "title": "Move teff and berbere to the kitchen store", "warehouse": wh.pk, "to_warehouse": kitchen_store.pk, "lines": [line("TEFF", 30), line("BERB", 2)]})
        send(r4, store)
        if ok(r4):
            step(lambda: rs.transfer(r4, admin, today))
            step(lambda: rs.close(r4, admin, "Done"))
        # 5 payment request waiting
        r5 = save(fin, {"kind": "payment", "title": "Advance to the coffee supplier", "justification": "50% advance on the next delivery.", "lines": [{"description": "Advance", "qty": 1, "est_price": 30000}]})
        send(r5, fin)
        # 6 rejected
        r7 = save(hotel, {"kind": "asset", "title": "New espresso machine for the lobby cafe", "justification": "The old one breaks down weekly.", "lines": [{"description": "Espresso machine, 2 group", "qty": 1, "est_price": 185000}]})
        send(r7, hotel)
        r7 and step(lambda: rs.decide(r7, admin, "reject", "Not in this year's budget. Ask again after the repair quote."))
        # 7 returned for changes
        r8 = save(store, {"kind": "purchase", "title": "Cleaning supplies", "lines": [{"description": "Detergent 20 l", "qty": 4, "est_price": 900}]})
        send(r8, store)
        r8 and step(lambda: rs.decide(r8, admin, "return", "Please add the supplier quotation and the quantity of mops."))
        # 8 cancelled by the requester
        r9 = save(recep, {"kind": "custom", "title": "Staff uniforms for the restaurant", "justification": "Postponed to next quarter."})
        send(r9, recep)
        r9 and step(lambda: rs.cancel(r9, recep))
        # 9 service request turned into a work order
        r10 = save(recep, {"kind": "service", "title": "Extractor fan noisy in the lobby cafe", "department": "Cafe", "justification": "Loud rattling since Monday."})
        send(r10, recep)
        if ok(r10):
            from apps.properties.models import Property
            prop = Property.objects.filter(organization=org).first()
            if prop:
                step(lambda: rs.make_work_order(r10, admin, prop))
        # 10 payment done outside the program, then closed
        r11 = save(fin, {"kind": "payment", "title": "Pay the gas supplier", "justification": "Monthly gas for the kitchen.", "lines": [{"description": "Gas refill x4", "qty": 4, "est_price": 2200}]})
        send(r11, fin)
        if ok(r11):
            step(lambda: rs.mark_fulfilled(r11, admin, "Paid in cash, receipt attached", "CASH-001"))
        # 11 low-stock proposal (draft made by the program)
        prop_items = rs.proposals(org)
        if prop_items:
            step(lambda: rs.save_request(org, store, {"kind": "purchase", "title": "Restock low items", "source": "low_stock", "justification": "Proposed automatically: stock is at or below the reorder level.",
                                                      "lines": [{"item": p["item"], "qty": p["suggested"], "est_price": p["avg_cost"]} for p in prop_items]}))
        sup = Supplier.objects.filter(organization=org).first()
        if sup:
            r6 = step(lambda: rs.save_request(org, store, {"kind": "purchase", "title": "Cooking oil for the month", "lines": [line("OIL", 40, 180)]}))
            if r6 and step(lambda: rs.submit(r6, store)) and step(lambda: rs.decide(r6, admin, "approve", "")):
                step(lambda: rs.make_po(r6, admin, sup, date.today()))
