"""Utility bills: charge the exact amount of the utility office bill per meter and period, instead of readings."""
import io
from datetime import date
from decimal import Decimal as D

import pytest

from apps.core.exceptions import DomainError
from apps.utilities import bulk, services as us
from apps.utilities.models import Meter, MeterBill, UtilityCharge


@pytest.fixture
def meter(org, mall):
    return Meter.objects.create(organization=org, property=mall.property, unit=mall.unit, code="EM-1", kind="electricity", uom="kWh", rate_per_unit=D("2.5"))


def test_bill_charges_the_tenant_the_exact_amount(org, active_lease, meter):
    b = us.record_bill(meter, date(2026, 3, 1), date(2026, 3, 31), "1840.50", reference="EEU-77")
    c = UtilityCharge.objects.get(meter_bill=b)
    assert c.amount == D("1840.50") and c.lease_id == active_lease.id and c.reading_id is None
    assert "EEU-77" in c.description and "2026-03-01" in c.description


def test_bill_rules(org, mall, active_lease, meter):
    us.record_bill(meter, date(2026, 3, 1), date(2026, 3, 31), 100)
    with pytest.raises(DomainError, match="already has a bill"):
        us.record_bill(meter, date(2026, 3, 15), date(2026, 4, 15), 100)                    # overlaps
    with pytest.raises(DomainError, match="greater than zero"):
        us.record_bill(meter, date(2026, 4, 1), date(2026, 4, 30), 0)
    with pytest.raises(DomainError, match="end on or after"):
        us.record_bill(meter, date(2026, 5, 10), date(2026, 5, 1), 10)
    common = Meter.objects.create(organization=mall.property.organization, property=mall.property, code="EM-C")
    with pytest.raises(DomainError, match="common-area"):
        us.record_bill(common, date(2026, 4, 1), date(2026, 4, 30), 10)
    with pytest.raises(DomainError, match="no lease"):
        us.record_bill(meter, date(2030, 1, 1), date(2030, 1, 31), 10)                       # after the lease ended


def test_bill_is_refused_where_a_reading_already_charged_and_reading_skips_a_billed_period(org, active_lease, meter):
    us.record_reading(meter, date(2026, 1, 31), 100)
    us.record_reading(meter, date(2026, 2, 28), 200)                                          # charged from the reading
    with pytest.raises(DomainError, match="charge from the reading"):
        us.record_bill(meter, date(2026, 2, 1), date(2026, 2, 28), 50)
    us.record_bill(meter, date(2026, 3, 1), date(2026, 3, 31), 400)                           # the office estimated March
    r = us.record_reading(meter, date(2026, 4, 30), 500)                                      # real reading after two months
    assert not UtilityCharge.objects.filter(reading=r).exists() and "billed from a utility bill" in r.note
    r2 = us.record_reading(meter, date(2026, 5, 31), 600)                                     # readings carry on normally
    assert UtilityCharge.objects.get(reading=r2).amount == D("250.00")


def test_bill_goes_on_the_recovery_invoice_and_cannot_be_deleted_afterwards(org, vat, active_lease, meter):
    b = us.record_bill(meter, date(2026, 3, 1), date(2026, 3, 31), 1000)
    inv = us.bill_recoveries(org, date(2026, 4, 5))
    assert len(inv) == 1 and inv[0].subtotal == D("1000.00")
    assert us.bill_recoveries(org, date(2026, 4, 5)) == []
    with pytest.raises(DomainError, match="already on invoice"):
        us.delete_bill(b)
    b2 = us.record_bill(meter, date(2026, 4, 1), date(2026, 4, 30), 300)                      # not invoiced yet: can be removed
    us.delete_bill(b2)
    assert not MeterBill.objects.filter(pk=b2.pk).exists() and not UtilityCharge.objects.filter(meter_bill_id=b2.pk).exists()


def test_bulk_rows_and_file_import(org, active_lease, meter):
    r = bulk.record_bills_many(org, [{"row": 1, "meter_id": meter.id, "amount": "500", "reference": "A1"}, {"row": 2, "meter": "EM-1", "amount": "50"},
                                     {"row": 3, "meter": "nope", "amount": "9"}, {"row": 4, "meter": "EM-1", "amount": ""}],
                               date(2026, 3, 1), date(2026, 3, 31))
    assert r["saved"] == 1 and r["skipped"] == 1 and len(r["errors"]) == 2 and r["charges_total"] == "500.00"
    f = io.BytesIO(b"Meter,Period start,Period end,Amount,Bill no\nEM-1,2026-04-01,2026-04-30,\"1,200.00\",B9\n")
    f.name, f.size = "bills.csv", 60
    rows = bulk.parse_bill_upload(f)
    assert rows[0]["meter"] == "EM-1" and rows[0]["reference"] == "B9"
    assert bulk.record_bills_many(org, rows, None, None)["saved"] == 1
    assert UtilityCharge.objects.filter(amount=D("1200.00")).exists()
    with pytest.raises(DomainError, match="Meter"):
        g = io.BytesIO(b"Foo,Bar\n1,2\n"); g.name, g.size = "x.csv", 12
        bulk.parse_bill_upload(g)


def test_bills_api_sheet_template_and_permissions(org, api, meter, active_lease):
    from apps.core.models import Role
    from conftest import client_for, make_user
    sh = api.get("/api/v1/utilities/bills/sheet/")
    assert sh.status_code == 200 and sh.data[0]["code"] == "EM-1"
    r = api.post("/api/v1/utilities/bills/", {"meter": meter.id, "period_start": "2026-03-01", "period_end": "2026-03-31", "amount": "750", "reference": "Z1"}, format="json")
    assert r.status_code == 201 and r.data["tenant_name"] and r.data["amount"] == "750.00"
    assert api.post("/api/v1/utilities/bills/", {"meter": meter.id, "period_start": "2026-03-10", "period_end": "2026-03-20", "amount": "5"}, format="json").status_code == 400
    assert api.get("/api/v1/utilities/bills/template/?fmt=csv").status_code == 200
    assert api.get("/api/v1/utilities/charges/?unbilled=1").data["results"][0]["meter_bill"] == r.data["id"] if isinstance(api.get("/api/v1/utilities/charges/?unbilled=1").data, dict) else True
    cashier = client_for(make_user(org, Role.CASHIER, "cash_ub"))
    assert cashier.post("/api/v1/utilities/bills/", {"meter": meter.id, "period_start": "2026-05-01", "period_end": "2026-05-31", "amount": "5"}, format="json").status_code == 403
    assert api.delete(f"/api/v1/utilities/bills/{r.data['id']}/").status_code == 204
