"""Batch 56: delete only what nothing depends on; deleting an asset reverses its journals so the books stay right."""
from datetime import date
from decimal import Decimal as D

from apps.accounting import services as acc
from apps.assets import services as asv
from apps.assets.models import FixedAsset


def _net(org, code):
    r = next((x for x in acc.trial_balance(org)["rows"] if x["code"] == code), None)
    return (r["debit"] - r["credit"]) if r else D(0)


def test_deleting_an_asset_reverses_purchase_and_depreciation(org, api):
    a = asv.register_asset(org, "D1", "Truck", 12000, 12, date(2026, 1, 1), purchase_method="cash")
    asv.run_depreciation(org, date(2026, 3, 31))
    assert _net(org, "1400") == D("12000.00") and _net(org, "5950") == D("3000.00")
    r = api.delete(f"/api/v1/assets/{a.id}/")
    assert r.status_code == 204, getattr(r, "data", None)
    assert not FixedAsset.objects.filter(pk=a.pk).exists()
    assert _net(org, "1400") == 0 and _net(org, "1410") == 0 and _net(org, "5950") == 0
    assert acc.trial_balance(org)["balanced"]


def test_disposed_asset_cannot_be_deleted(org, api):
    a = asv.register_asset(org, "D2", "Van", 6000, 12, date(2026, 1, 1), in_ledger=True)
    asv.dispose_asset(a, date(2026, 3, 1), 0, "cash", "x")
    assert api.delete(f"/api/v1/assets/{a.id}/").status_code == 400


def test_record_with_dependents_is_refused_with_a_plain_message(org, api, mall):
    r = api.delete(f"/api/v1/buildings/{mall.building.id}/")
    assert r.status_code == 400 and "used by" in str(r.data)
    assert api.delete(f"/api/v1/units/{mall.unit2.id}/").status_code == 204       # a unit nothing refers to
    assert api.delete(f"/api/v1/floors/{mall.floor.id}/").status_code == 400      # still holds a unit


def test_tenant_with_a_lease_cannot_be_deleted_but_a_free_one_can(org, api, active_lease, tenant):
    assert api.delete(f"/api/v1/leasing/tenants/{tenant.id}/").status_code == 400
    from conftest import mk_tenant
    free = mk_tenant(org, "Free Tenant")
    assert api.delete(f"/api/v1/leasing/tenants/{free.id}/").status_code == 204


def test_portal_login_can_be_deleted(org, api, tenant):
    from apps.portals import services as portals
    from apps.core.models import User
    a = portals.create_account(org, "gone1", "Str0ng-portal-pass-1", tenant=tenant)
    assert api.delete(f"/api/v1/portals/accounts/{a.id}/").status_code == 204
    assert not User.objects.filter(username="gone1").exists()
