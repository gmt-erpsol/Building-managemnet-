from datetime import date
from decimal import Decimal

import pytest

from apps.accounting import services as acc
from apps.core.exceptions import DomainError
from apps.core.models import Role
from apps.maintenance import services as ms
from apps.maintenance.models import PreventiveTask
from conftest import make_user

D = Decimal
ON = date(2026, 3, 10)


def tb(org, code, side):
    row = next((r for r in acc.trial_balance(org)["rows"] if r["code"] == code), None)
    return row[side] if row else D("0")


def new_wo(org, mall, **kw):
    return ms.create_work_order(org=org, property=mall.property, unit=mall.unit, title="Leaking pipe", category="plumbing", **kw)


def test_full_lifecycle_posts_cost_once(org, mall):
    tech = make_user(org, Role.MAINTENANCE_TECHNICIAN, "tech1")
    wo = new_wo(org, mall)
    assert wo.status == "open" and wo.number.startswith("WO-")
    ms.assign(wo, tech)
    ms.start(wo)
    done = ms.complete(wo, 300, 200, "Replaced pipe", ON)
    assert done.status == "completed" and done.total_cost == D("500.00")
    assert tb(org, "5300", "debit") == D("500.00") and tb(org, "2300", "credit") == D("500.00")
    ms.close(done)
    with pytest.raises(DomainError):
        ms.complete(done, 1, 1, "again", ON)  # cannot complete twice
    assert acc.trial_balance(org)["balanced"]


def test_assignee_must_be_maintenance_staff_of_same_org(org, org2, mall):
    wo = new_wo(org, mall)
    with pytest.raises(DomainError):
        ms.assign(wo, make_user(org, Role.CASHIER, "cashier9"))
    with pytest.raises(DomainError):
        ms.assign(wo, make_user(org2, Role.MAINTENANCE_TECHNICIAN, "foreign"))


def test_unit_must_belong_to_property(org, mall, hotel):
    from apps.properties.models import Property
    other = Property.objects.create(organization=org, code="P2", name="Other", kind="mall")
    with pytest.raises(DomainError, match="property"):
        ms.create_work_order(org=org, property=other, unit=mall.unit, title="x")


def test_zero_cost_posts_no_journal(org, mall):
    wo = ms.start(new_wo(org, mall))
    done = ms.complete(wo, 0, 0, "Adjusted", ON)
    assert done.journal_id is None and tb(org, "5300", "debit") == 0


def test_tenant_recharge_creates_invoice_with_tax(org, vat, mall, active_lease):
    wo = ms.start(new_wo(org, mall, charge_tenant=True, recharge_amount=600))
    done = ms.complete(wo, 400, 100, "Fixed", ON)
    inv = done.recharge_invoice
    assert inv.subtotal == D("600.00") and inv.tax_amount == D("90.00") and inv.tenant_id == active_lease.tenant_id
    assert acc.trial_balance(org)["balanced"]


def test_recharge_without_lease_is_refused_and_nothing_posted(org, mall):
    wo = ms.start(new_wo(org, mall, charge_tenant=True, recharge_amount=600))
    with pytest.raises(DomainError, match="lease"):
        ms.complete(wo, 400, 100, "Fixed", ON)
    assert tb(org, "5300", "debit") == 0  # all-or-nothing


def test_cancel_rules(org, mall):
    wo = new_wo(org, mall)
    assert ms.cancel(wo).status == "cancelled"
    with pytest.raises(DomainError):
        ms.start(wo)


def test_preventive_generation_is_idempotent(org, mall):
    PreventiveTask.objects.create(organization=org, property=mall.property, title="Generator service", every_days=30, next_due=date(2026, 3, 1))
    assert len(ms.generate_preventive(org, date(2026, 3, 5))) == 1
    assert ms.generate_preventive(org, date(2026, 3, 5)) == []
    assert len(ms.generate_preventive(org, date(2026, 3, 31))) == 1
