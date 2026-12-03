from datetime import date
from decimal import Decimal

import pytest

from apps.accounting import services as acc
from apps.core.exceptions import DomainError
from apps.leasing import services as ls
from apps.utilities import services as us
from apps.utilities.models import Meter, ServiceChargePool, ServiceChargeShare, UtilityCharge
from conftest import mk_lease, mk_tenant

D = Decimal


def tb(org, code, side):
    row = next((r for r in acc.trial_balance(org)["rows"] if r["code"] == code), None)
    return row[side] if row else D("0")


@pytest.fixture
def meter(org, mall):
    return Meter.objects.create(organization=org, property=mall.property, unit=mall.unit, code="EM-1", kind="electricity", uom="kWh", rate_per_unit=D("2.5"))


def test_readings_must_move_forward(org, meter):
    us.record_reading(meter, date(2026, 1, 31), 100)
    with pytest.raises(DomainError, match="lower"):
        us.record_reading(meter, date(2026, 2, 28), 90)
    with pytest.raises(DomainError, match="later"):
        us.record_reading(meter, date(2026, 1, 31), 120)
    us.record_reading(meter, date(2026, 2, 28), 100)  # equal is allowed (no consumption)


def test_first_reading_is_baseline_and_charge_follows_consumption(org, active_lease, meter):
    first = us.record_reading(meter, date(2026, 1, 31), 100)
    assert first.consumption == 0 and not UtilityCharge.objects.exists()
    r = us.record_reading(meter, date(2026, 2, 28), 300)
    assert r.consumption == D("200") and r.charge.amount == D("500.00") and r.charge.lease_id == active_lease.id


def test_vacant_unit_and_common_meter_are_not_billed(org, mall, active_lease):
    vacant = Meter.objects.create(organization=org, property=mall.property, unit=mall.unit2, code="EM-2", rate_per_unit=D("2"))
    common = Meter.objects.create(organization=org, property=mall.property, code="EM-C", rate_per_unit=D("2"))
    for m in (vacant, common):
        us.record_reading(m, date(2026, 1, 31), 10)
        us.record_reading(m, date(2026, 2, 28), 50)
    assert UtilityCharge.objects.count() == 0


def test_bill_recoveries_posts_balanced_invoice_with_tax_and_is_idempotent(org, vat, active_lease, meter):
    us.record_reading(meter, date(2026, 1, 31), 100)
    us.record_reading(meter, date(2026, 2, 28), 300)
    inv = us.bill_recoveries(org, date(2026, 3, 1))
    assert len(inv) == 1 and inv[0].subtotal == D("500.00") and inv[0].tax_amount == D("75.00") and inv[0].total == D("575.00")
    assert tb(org, "4400", "credit") == D("500.00") and acc.trial_balance(org)["balanced"]
    assert us.bill_recoveries(org, date(2026, 3, 1)) == []
    assert UtilityCharge.objects.filter(invoice__isnull=True).count() == 0


def _two_leases(org, mall, vat=None, second_start=date(2026, 1, 1)):
    a = ls.activate_lease(mk_lease(org, mk_tenant(org, "A"), mall.unit))
    b = ls.activate_lease(mk_lease(org, mk_tenant(org, "B"), mall.unit2, start_date=second_start, rent_commencement_date=second_start))
    return a, b


def test_pool_allocation_by_area_sums_exactly(org, mall):
    a, b = _two_leases(org, mall)
    pool = ServiceChargePool.objects.create(organization=org, property=mall.property, name="Security Jan", period_start=date(2026, 1, 1),
                                            period_end=date(2026, 1, 31), total_cost=D("1500"), method="area")
    us.allocate_pool(pool)
    shares = {s.lease_id: s.amount for s in pool.shares.all()}
    assert shares[a.id] == D("1000.00") and shares[b.id] == D("500.00")
    with pytest.raises(DomainError, match="already"):
        us.allocate_pool(pool)


def test_pool_equal_and_prorated_and_rounding(org, mall):
    a, b = _two_leases(org, mall, second_start=date(2026, 1, 16))
    eq = ServiceChargePool.objects.create(organization=org, property=mall.property, name="Cleaning", period_start=date(2026, 1, 1),
                                          period_end=date(2026, 1, 31), total_cost=D("1000.01"), method="equal")
    us.allocate_pool(eq)
    s = {x.lease_id: x.amount for x in eq.shares.all()}
    assert sum(s.values()) == D("1000.01") and s[a.id] > s[b.id]  # B only occupied 16 of 31 days


def test_pool_with_no_leases_is_refused(org, mall):
    pool = ServiceChargePool.objects.create(organization=org, property=mall.property, name="X", period_start=date(2026, 1, 1),
                                            period_end=date(2026, 1, 31), total_cost=D("10"))
    with pytest.raises(DomainError, match="nobody"):
        us.allocate_pool(pool)


def test_service_charge_shares_are_billed_once(org, vat, mall):
    a, b = _two_leases(org, mall)
    pool = ServiceChargePool.objects.create(organization=org, property=mall.property, name="Security", period_start=date(2026, 1, 1),
                                            period_end=date(2026, 1, 31), total_cost=D("1500"))
    us.allocate_pool(pool)
    assert us.bill_recoveries(org, date(2026, 1, 20)) == []  # period not finished yet
    invs = us.bill_recoveries(org, date(2026, 2, 5))
    assert len(invs) == 2 and sum(i.subtotal for i in invs) == D("1500.00") and sum(i.tax_amount for i in invs) == D("225.00")
    assert tb(org, "4300", "credit") == D("1500.00") and acc.trial_balance(org)["balanced"]
    assert us.bill_recoveries(org, date(2026, 2, 5)) == []


def test_pool_flat_split_ignores_days(org, mall):
    """Batch 49: 'Same amount per lease' gives equal shares even when one tenant was there for only half the period."""
    a, b = _two_leases(org, mall, second_start=date(2026, 1, 16))
    flat = ServiceChargePool.objects.create(organization=org, property=mall.property, name="Cleaning flat", period_start=date(2026, 1, 1),
                                            period_end=date(2026, 1, 31), total_cost=D("1000.00"), method="flat")
    us.allocate_pool(flat)
    s = {x.lease_id: x.amount for x in flat.shares.all()}
    assert s[a.id] == D("500.00") and s[b.id] == D("500.00")
