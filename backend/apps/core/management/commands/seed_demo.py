"""Clearly-labelled DEMO data, created only through the real business workflows
(leases -> billing -> payments -> ledger; reservations -> check-in -> night audit -> check-out)."""
from datetime import date, timedelta
from decimal import Decimal

from django.core.management import call_command
from django.core.management.base import BaseCommand

from apps.accounting import services as acc
from apps.accounting.models import Account, TaxRate
from apps.billing import services as bill
from apps.billing.models import Invoice
from apps.core.exceptions import DomainError
from apps.core.models import Organization
from apps.hotel import services as hs
from apps.hotel.models import Guest, Hotel, HousekeepingTask, Reservation, Room, RoomType
from apps.leasing import services as ls
from apps.leasing.models import Lease, Tenant
from apps.properties.models import Building, Floor, Property, Unit

SHOPS = ["Abyssinia Fashion", "Selam Electronics", "Gojo Coffee House", "Meskerem Pharmacy", "Tana Bookstore",
         "Lucy Sports", "Blue Nile Bakery", "Habesha Boutique", "Sheger Mobile", "Zebra Optical", "Wegen Jewelry",
         "Kokeb Shoes", "Addis Perfume", "Afro Gadgets", "Lalibela Crafts", "Entoto Outdoor", "Walia Kids", "Ras Dashen Tailors",
         "Awash Telecom Shop", "Simien Pastries", "Dallol Cosmetics", "Harar Spices", "Gihon Pizza", "Unity Stationery",
         "Mekelle Leather", "Bahir Dar Fresh Juice", "Arada Gifts", "Piassa Watches", "Merkato Fabrics", "Lake Tana Fish Grill",
         "Debre Law Office", "Axum Travel", "Gonder Accounting", "Hawassa Dental Clinic", "Dire IT Solutions", "Jimma Insurance Agency"]
GUESTS = ["Dawit Alemu", "Hanna Bekele", "Yonas Tesfaye", "Sara Johnson", "Michael Weber", "Tigist Haile", "Abel Mekonnen",
          "Liya Girma", "Chen Wei", "Fatima Ali", "Samuel Kebede", "Marta Rossi", "Kebede Tadesse", "Amina Mohammed",
          "Daniel Assefa", "Eden Worku", "Peter Okafor", "Selamawit Desta", "Robel Fikru", "Helen Martin"]
METHODS = ["cash", "bank_transfer", "telebirr", "cheque", "pos"]


class Command(BaseCommand):
    help = "Create a DEMO organization. Not for production. Its administrator record has no login: open the company as the platform owner (Administrator)."

    def handle(self, *a, **o):
        today = date.today()
        y = today.year
        org = o.get("org") or Organization.objects.filter(slug="demo").first()
        if not org:
            call_command("bootstrap_org", name="Demo Mall Co", slug="demo", admin="demo-admin", password="x",
                         fy_start=f"{y}-01-01")
            org = Organization.objects.get(slug="demo")
            # the seeding needs an administrator record to put its entries under, but it is not a login: no password, inactive
            from apps.core.models import User
            ghost = User.objects.get(username="demo-admin")
            ghost.set_unusable_password(); ghost.is_active = False; ghost.save()
            org.is_demo = True
            org.save(update_fields=["is_demo"])
        if Property.objects.filter(organization=org).exists():
            self.stdout.write("Demo data already present."); return
        m = lambda k: acc.mapped_account(org, k)
        TaxRate.objects.create(organization=org, code="VAT", name="VAT (DEMO rate - configure per current law)",
                               rate_percent=Decimal("15"), effective_from=date(y, 1, 1),
                               payable_account=Account.objects.get(organization=org, code="2200"))
        acc.create_journal(organization=org, date=date(y, 1, 1), memo="DEMO: Owner capital introduced",
                           lines=[{"account": m("bank"), "debit": 8000000}, {"account": m("owner_capital"), "credit": 8000000}],
                           idempotency_key="demo-capital")

        # ---- property structure
        prop = Property.objects.create(organization=org, code="BOLE", name="Bole Mega Mall (demo)", kind="mixed",
                                       city="Addis Ababa", address="Bole Road")
        b = Building.objects.create(organization=org, property=prop, code="A", name="Block A")
        layout = [(-1, "Basement parking", "parking", "operational", "P", "parking", 10),
                  (0, "Ground floor", "retail", "operational", "G", "shop", 20),
                  (1, "First floor", "retail", "operational", "F", "shop", 15),
                  (2, "Second floor", "office", "operational", "O", "office", 12),
                  (3, "Third floor (planned expansion)", "future", "planned", "", "", 0)]
        floors, units = {}, []
        for level, name, usage, status, pre, utype, n in layout:
            fl = Floor.objects.create(organization=org, building=b, level=level, name=name, intended_usage=usage, status=status)
            floors[level] = fl
            for i in range(1, n + 1):
                u = Unit.objects.create(organization=org, floor=fl, code=f"{pre}{i:02d}", unit_type=utype,
                                        area_sqm=Decimal(18 + (i * 7) % 40), base_rate_per_sqm=Decimal(420 + level * 60 + (i % 5) * 10))
                units.append(u)

        # ---- tenants & leases (real workflow)
        lease_units = [u for u in units if u.floor.level in (0, 1, 2)]
        leased = []
        skip = {"G17", "G18", "G19", "G20", "F13", "F14", "F15", "O09", "O10", "O11", "O12"}
        for idx, u in enumerate([x for x in lease_units if x.code not in skip]):
            t = Tenant.objects.create(organization=org, legal_name=SHOPS[idx % len(SHOPS)] + (" PLC" if idx % 3 == 0 else ""),
                                      kind="private_company", tin=f"00{4000 + idx}", phone=f"+25191{1000000 + idx * 137}",
                                      email=f"info{idx}@example.com", business_sector="Retail" if u.floor.level < 2 else "Services",
                                      status="approved")
            rent = (u.area_sqm * u.base_rate_per_sqm).quantize(Decimal("0.01"))
            lease = Lease.objects.create(organization=org, contract_no=f"LS-{y}-{idx + 1:06d}", tenant=t, unit=u,
                                         start_date=date(y, 1, 1), end_date=date(y + 1, 12, 31),
                                         rent_commencement_date=date(y, 1, 1), monthly_rent=rent,
                                         service_charge=(u.area_sqm * 40).quantize(Decimal("0.01")),
                                         security_deposit=rent * 3, escalation_percent=Decimal("10"), escalation_months=12)
            ls.activate_lease(lease)
            bill.record_payment(org=org, tenant=t, lease=lease, purpose="deposit", amount=rent * 3, method="bank_transfer",
                                date=date(y, 1, 2), reference=f"DEMO-DEP-{idx}")
            leased.append(lease)
        for code, st in (("G17", "reserved"), ("G18", "under_renovation"), ("F13", "under_negotiation"), ("P09", "unavailable")):
            Unit.objects.filter(organization=org, code=code).update(status=st)

        # ---- monthly billing, collections, expenses (real workflow)
        late = {l.tenant_id for i, l in enumerate(leased) if i % 7 == 0}
        n = 0
        for mo in range(1, today.month + 1):
            first = date(y, mo, 1)
            bill.generate_invoices(org, first)
            pay_day = min(date(y, mo, 10), today)
            for inv in Invoice.objects.filter(organization=org, issue_date=first, kind="invoice"):
                if inv.tenant_id in late and mo >= today.month - 2:
                    continue
                if mo == today.month and inv.pk % 3 == 0:
                    continue
                n += 1
                bill.record_payment(org=org, tenant=inv.tenant, amount=inv.total, method=METHODS[n % 5], date=pay_day,
                                    reference=f"DEMO-PAY-{n}", invoice=inv)
            d = min(date(y, mo, 27), today)
            for key, exp_key, amt in (("util", "utilities_expense", 52000 + mo * 800), ("maint", "maintenance_expense", 31000)):
                acc.create_journal(organization=org, date=d, memo=f"DEMO: {key} paid", idempotency_key=f"demo-{key}-{mo}",
                                   lines=[{"account": m(exp_key), "debit": amt, "property": prop}, {"account": m("bank"), "credit": amt}])

        # ---- hotel (real workflow)
        hb = Building.objects.create(organization=org, property=prop, code="H", name="Hotel Block")
        hotel = Hotel.objects.create(organization=org, property=prop, code="BGH", name="Bole Grand Hotel (demo)")
        types = {k: RoomType.objects.create(organization=org, hotel=hotel, name=k, base_rate=Decimal(r), max_occupancy=o)
                 for k, r, o in (("Standard", 2800, 2), ("Deluxe", 4200, 3), ("Suite", 7500, 4))}
        for lvl, tname, cnt in ((3, "Standard", 8), (4, "Deluxe", 8), (5, "Suite", 4)):
            fl = Floor.objects.create(organization=org, building=hb, level=lvl, name=f"Hotel floor {lvl}", intended_usage="hotel")
            for i in range(1, cnt + 1):
                Room.objects.create(organization=org, hotel=hotel, floor=fl, room_type=types[tname], number=f"{lvl}{i:02d}")
        guests = [Guest.objects.create(organization=org, full_name=g, phone=f"+25192{2000000 + i * 311}", nationality="Ethiopia" if i % 3 else "Other")
                  for i, g in enumerate(GUESTS)]
        start = today - timedelta(days=28)
        plan, tnames = [], list(types)
        for i in range(70):
            plan.append((start + timedelta(days=(i * 3) % 36), 1 + (i % 4), tnames[i % 3 if i % 5 else 0], guests[i % len(guests)],
                         ["direct", "walk_in", "corporate", "agency", "phone"][i % 5]))
        reservations = []
        for ci, nights, tn, g, src in plan:
            try:
                r = hs.create_reservation(hotel=hotel, guest=g, room_type=types[tn], check_in=ci, check_out=ci + timedelta(days=nights),
                                          source=src, adults=1 + (nights % 2))
                reservations.append(r)
                if ci > today and nights > 1:
                    hs.take_payment(r, Decimal(types[tn].base_rate), "bank_transfer", today, kind="deposit")
            except DomainError:
                continue
        d = start
        while d <= today:
            for r in [x for x in Reservation.objects.filter(hotel=hotel, status="checked_in", check_out=d)] if d < today else []:
                f = hs.folio(r)
                due = f["charges_total"] - f["paid"] - f["deposit_balance"]
                if due > 0:
                    hs.take_payment(r, due, METHODS[r.pk % 5], d)
                hs.check_out(r, on=d)
            for t in HousekeepingTask.objects.filter(organization=org, status="pending"):
                hs.start_cleaning(t); hs.complete_cleaning(t)
            arrivals = list(Reservation.objects.filter(hotel=hotel, status="reserved", check_in=d))
            for k, r in enumerate(arrivals):
                if d == today and k % 3 == 2:
                    continue  # leave some of today's arrivals pending for the demo front desk
                try:
                    hs.check_in(r, on=d)
                except DomainError:
                    pass
            if d < today:
                hs.night_audit(hotel, d)
            d += timedelta(days=1)
        self.stdout.write(self.style.SUCCESS(
            f"Demo data created: {len(leased)} leases, {Invoice.objects.filter(organization=org).count()} invoices, "
            f"{Reservation.objects.filter(organization=org).count()} reservations."))
        from .seed_demo_ops import Command as OpsCommand
        OpsCommand(stdout=self.stdout).handle(org=org, actor=o.get("actor"))
        from .seed_demo_hr import Command as HrCommand
        HrCommand(stdout=self.stdout).handle(org=org, actor=o.get("actor"))
        from .seed_demo_fnb import Command as FnbCommand
        FnbCommand(stdout=self.stdout).handle(org=org, actor=o.get("actor"))
