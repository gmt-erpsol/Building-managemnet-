"""Batch 52: standard depreciation classes are installed by default and stay editable."""
from decimal import Decimal as D

from apps.accounting.models import AccountingSettings
from apps.assets import services as asv
from apps.assets.defaults import MARKER, STANDARD, ensure_defaults_once, install_standard_classes
from apps.assets.models import AssetCategory


def test_new_company_has_the_standard_classes(org):
    codes = set(AssetCategory.objects.filter(organization=org).values_list("code", flat=True))
    assert codes == {c[0] for c in STANDARD}
    land = AssetCategory.objects.get(organization=org, code="LAND")
    assert land.method == "none"
    veh = AssetCategory.objects.get(organization=org, code="VEH")
    assert veh.life_months == 60 and veh.salvage_percent == D("10")


def test_every_standard_class_is_valid_for_registering_an_asset(org):
    for c in AssetCategory.objects.filter(organization=org):
        if c.method == "none":
            continue
        asv.validate_method(c.method, c.life_months, c.rate_percent)


def test_edits_and_deletes_survive_and_list_does_not_bring_them_back(org, api):
    c = AssetCategory.objects.get(organization=org, code="COMP")
    assert api.patch(f"/api/v1/asset-classes/{c.id}/", {"life_months": 36}, format="json").status_code == 200
    assert api.delete(f"/api/v1/asset-classes/{AssetCategory.objects.get(organization=org, code='TOOLS').id}/").status_code == 204
    rows = api.get("/api/v1/asset-classes/").data
    rows = rows["results"] if isinstance(rows, dict) else rows
    codes = {r["code"] for r in rows}
    assert "TOOLS" not in codes and next(r for r in rows if r["code"] == "COMP")["life_months"] == 36
    assert MARKER in AccountingSettings.objects.get(organization=org).seeded_events


def test_existing_company_gets_them_on_first_visit_only(org, api):
    AssetCategory.objects.filter(organization=org).delete()
    s = AccountingSettings.objects.get(organization=org)
    s.seeded_events = [e for e in s.seeded_events if e != MARKER]
    s.save()
    assert api.get("/api/v1/asset-classes/").status_code == 200
    assert AssetCategory.objects.filter(organization=org).count() == len(STANDARD)
    assert ensure_defaults_once(org) == 0


def test_load_standard_adds_only_missing_and_never_changes_existing(org, api):
    c = AssetCategory.objects.get(organization=org, code="VEH")
    c.life_months = 84
    c.save()
    AssetCategory.objects.filter(organization=org, code="SOFT").delete()
    r = api.post("/api/v1/asset-classes/load-standard/")
    assert r.status_code == 200 and r.data["created"] == 1
    c.refresh_from_db()
    assert c.life_months == 84
    assert install_standard_classes(org) == 0
