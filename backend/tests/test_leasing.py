from datetime import date
from decimal import Decimal

import pytest

from apps.core.exceptions import DomainError
from apps.leasing import services as ls
from apps.leasing.models import Lease
from conftest import mk_lease, mk_tenant


def test_activation_occupies_unit_and_builds_schedule(org, tenant, mall):
    lease = ls.activate_lease(mk_lease(org, tenant, mall.unit))
    mall.unit.refresh_from_db()
    assert lease.status == "active" and mall.unit.status == "occupied"
    items = list(lease.schedule.order_by("period_start"))
    assert len(items) == 24
    assert items[0].rent_amount == Decimal("10000.00") and items[11].rent_amount == Decimal("10000.00")
    assert items[12].rent_amount == Decimal("11000.00")  # 10% escalation after 12 months
    assert items[0].service_amount == Decimal("500.00")


def test_overlapping_active_lease_is_blocked(org, mall):
    ls.activate_lease(mk_lease(org, mk_tenant(org, "A"), mall.unit))
    other = mk_lease(org, mk_tenant(org, "B"), mall.unit, start_date=date(2026, 6, 1), end_date=date(2026, 12, 31),
                     rent_commencement_date=date(2026, 6, 1))
    with pytest.raises(DomainError):
        ls.activate_lease(other)


def test_non_overlapping_future_lease_on_same_unit_needs_free_unit(org, mall):
    first = ls.activate_lease(mk_lease(org, mk_tenant(org, "A"), mall.unit, end_date=date(2026, 12, 31)))
    nxt = mk_lease(org, mk_tenant(org, "B"), mall.unit, start_date=date(2027, 1, 1), end_date=date(2027, 12, 31),
                   rent_commencement_date=date(2027, 1, 1))
    with pytest.raises(DomainError, match="not available"):  # unit still occupied by the first lease
        ls.activate_lease(nxt)


def test_unapproved_tenant_cannot_get_active_lease(org, mall):
    with pytest.raises(DomainError, match="approved"):
        ls.activate_lease(mk_lease(org, mk_tenant(org, "Pending", approved=False), mall.unit))


def test_rent_free_months_zero_the_rent(org, tenant, mall):
    lease = ls.activate_lease(mk_lease(org, tenant, mall.unit, rent_free_months=2))
    r = [i.rent_amount for i in lease.schedule.order_by("period_start")][:3]
    assert r == [Decimal("0.00"), Decimal("0.00"), Decimal("10000.00")]


def test_final_partial_period_is_prorated(org, tenant, mall):
    lease = ls.activate_lease(mk_lease(org, tenant, mall.unit, end_date=date(2026, 1, 15), escalation_months=0))
    items = list(lease.schedule.all())
    assert len(items) == 1 and items[0].rent_amount == Decimal("4838.71")  # 10000 * 15/31


def test_quarterly_frequency(org, tenant, mall):
    lease = ls.activate_lease(mk_lease(org, tenant, mall.unit, payment_frequency="quarterly", end_date=date(2026, 12, 31)))
    items = list(lease.schedule.order_by("period_start"))
    assert len(items) == 4 and items[0].rent_amount == Decimal("30000.00")


def test_terminate_frees_unit_and_drops_unbilled_future_periods(org, tenant, mall):
    lease = ls.activate_lease(mk_lease(org, tenant, mall.unit))
    ls.terminate_lease(lease, date(2026, 6, 30), "Tenant relocated")
    mall.unit.refresh_from_db()
    assert mall.unit.status == "available" and Lease.objects.get(pk=lease.pk).status == "terminated"
    assert lease.schedule.filter(period_start__gt=date(2026, 6, 30)).count() == 0
    assert lease.schedule.count() == 6  # periods Jan–Jun kept


def test_terminate_needs_reason(org, tenant, mall):
    lease = ls.activate_lease(mk_lease(org, tenant, mall.unit))
    with pytest.raises(DomainError):
        ls.terminate_lease(lease, date(2026, 6, 30), "  ")


def test_renewal_creates_draft_starting_next_day_and_can_activate(org, tenant, mall):
    old = ls.activate_lease(mk_lease(org, tenant, mall.unit, end_date=date(2026, 12, 31)))
    new = ls.renew_lease(old, date(2027, 12, 31), Decimal("12000"))
    assert new.status == "draft" and new.start_date == date(2027, 1, 1) and new.renewal_of_id == old.id
    ls.activate_lease(new)  # allowed: unit is held by the lease being renewed
    assert Lease.objects.get(pk=new.pk).status == "active"


def test_expiry_job_frees_unit(org, tenant, mall):
    ls.activate_lease(mk_lease(org, tenant, mall.unit, end_date=date(2026, 3, 31)))
    assert ls.expire_leases(org, date(2026, 4, 2)) == 1
    mall.unit.refresh_from_db()
    assert mall.unit.status == "available"
