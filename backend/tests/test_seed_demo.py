from django.core.management import call_command

from apps.accounting import services as acc
from apps.billing.models import Invoice
from apps.billing import services as bill
from apps.core.models import Organization
from apps.hotel.models import Hotel, Reservation
from apps.leasing.models import Lease


def test_demo_seed_runs_through_real_workflows_and_books_balance(db):
    call_command("seed_demo")
    org = Organization.objects.get(slug="demo")
    assert Lease.objects.filter(organization=org, status="active").count() == 36
    assert Invoice.objects.filter(organization=org).count() >= 36
    assert Reservation.objects.filter(organization=org, status="checked_in").exists()
    tb = acc.trial_balance(org)
    assert tb["balanced"]
    from datetime import date
    assert acc.balance_sheet(org, date.today())["balanced"]
    hotel_stats = __import__("apps.hotel.services", fromlist=["stats"]).stats(Hotel.objects.get(organization=org), date.today() - __import__("datetime").timedelta(days=30), date.today())
    assert hotel_stats["room_nights_sold"] > 0
    assert bill.aging(org, date.today())["totals"]["total"] >= 0
    from apps.construction.models import Project
    from apps.maintenance.models import WorkOrder
    from apps.portals.models import PortalAccount
    from apps.procurement import services as ps
    from apps.procurement.models import Supplier
    from apps.utilities.models import Meter, UtilityCharge
    assert Supplier.objects.filter(organization=org).count() == 3 and Meter.objects.filter(organization=org).exists()
    assert UtilityCharge.objects.filter(organization=org).exists() and WorkOrder.objects.filter(organization=org).count() >= 6
    assert Project.objects.filter(organization=org, status="active").count() == 1 and PortalAccount.objects.filter(organization=org).count() == 2
    inv_row = next((r for r in tb["rows"] if r["code"] == "1200"), None)
    assert ps.stock_valuation(org)["total_value"] == ((inv_row["debit"] - inv_row["credit"]) if inv_row else 0)  # sub-ledger equals ledger
    from apps.assets.models import FixedAsset
    assert FixedAsset.objects.filter(organization=org).count() == 1 and ps.withholding_balance(org) > 0
    assert FixedAsset.objects.get(organization=org).accumulated > 0
    call_command("seed_demo")  # second run is a no-op
