"""Batch 55: editing a registered asset, including a prospective change of its depreciation estimate."""
from datetime import date
from decimal import Decimal as D

import pytest

from apps.assets import services as asv
from apps.assets.models import AssetCategory, FixedAsset
from apps.core.exceptions import DomainError


def _asset(org, cost=12000, life=12, code="E1"):
    return asv.register_asset(org, code, "Generator", cost, life, date(2026, 1, 1), in_ledger=True)


def test_name_and_place_can_always_be_edited(org):
    a = _asset(org)
    asv.run_depreciation(org, date(2026, 2, 28))
    a = asv.update_asset(a, None, name="Generator A", category="Plant")
    assert a.name == "Generator A" and a.category == "Plant" and a.accumulated == D("2000.00")


def test_terms_can_be_replaced_when_nothing_is_booked(org):
    a = _asset(org)
    a = asv.update_asset(a, None, life_months=24, salvage_value=2400)
    assert a.life_months == 24 and a.salvage_value == D("2400.00") and a.revised_months == 0
    assert asv.schedule_for(a)[0] == D("400.00")


def test_estimate_change_after_booking_is_prospective_and_ends_exactly(org):
    a = _asset(org)                                     # 1,000 a month
    asv.run_depreciation(org, date(2026, 3, 31))        # Jan-Mar booked: 3,000
    a.refresh_from_db()
    assert a.accumulated == D("3000.00")
    a = asv.update_asset(a, None, life_months=24)        # 21 months left for the remaining 9,000
    assert a.revised_months == 3 and a.revised_base == D("9000.00")
    assert a.entries.count() == 3 and a.accumulated == D("3000.00")   # history untouched
    asv.run_depreciation(org, date(2026, 4, 30))
    a.refresh_from_db()
    assert a.entries.order_by("period_end").last().amount == D("428.57")
    from apps.accounting.seed import create_fiscal_year
    create_fiscal_year(org, date(2027, 1, 1), "FY2027")          # the last months fall in the next year
    asv.run_depreciation(org, date(2027, 12, 31))
    a.refresh_from_db()
    assert a.accumulated == D("12000.00") and a.entries.count() == 24


def test_new_residual_is_respected_after_booking(org):
    a = _asset(org)
    asv.run_depreciation(org, date(2026, 3, 31))
    a = asv.update_asset(a, None, salvage_value=1500)
    asv.run_depreciation(org, date(2026, 12, 31))
    a.refresh_from_db()
    assert a.accumulated == D("10500.00")               # cost 12,000 less the new residual 1,500


def test_refusals(org):
    a = _asset(org)
    asv.run_depreciation(org, date(2026, 6, 30))
    with pytest.raises(DomainError, match="cost cannot be changed"):
        asv.update_asset(a, None, cost=20000)
    with pytest.raises(DomainError, match="longer than that"):
        asv.update_asset(a, None, life_months=6)
    with pytest.raises(DomainError, match="net book value"):
        asv.update_asset(a, None, salvage_value=7000)
    asv.dispose_asset(a, date(2026, 8, 1), 0, "cash", "x")
    with pytest.raises(DomainError, match="disposed"):
        asv.update_asset(a, None, life_months=36)


def test_asset_class_can_be_applied_and_api_edit_works(org, api):
    a = _asset(org)
    veh = AssetCategory.objects.get(organization=org, code="VEH")
    r = api.post(f"/api/v1/assets/{a.id}/edit/", {"asset_category": veh.id}, format="json")
    assert r.status_code == 200, r.data
    a.refresh_from_db()
    assert a.life_months == 60 and a.salvage_value == D("1200.00") and a.asset_category_id == veh.id
    assert api.post(f"/api/v1/assets/{a.id}/edit/", {"cost": 5}, format="json").status_code == 400
