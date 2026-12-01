from datetime import date

from apps.accounting import services as acc
from apps.properties.models import Building, Floor, Property, Unit


def test_dashboard_reflects_real_data(org, api):
    p = Property.objects.create(organization=org, code="P", name="P", kind="mall")
    b = Building.objects.create(organization=org, property=p, code="A", name="A")
    f = Floor.objects.create(organization=org, building=b, level=0, name="G")
    for i, st in enumerate(["occupied", "occupied", "available", "under_construction"]):
        Unit.objects.create(organization=org, floor=f, code=str(i), area_sqm=10, status=st)
    today = date.today()
    acc.create_journal(organization=org, date=date(today.year, 1, 15), lines=[
        {"account": acc.mapped_account(org, "bank"), "debit": 1000},
        {"account": acc.mapped_account(org, "rental_income"), "credit": 1000}])
    d = api.get("/api/v1/dashboard/summary/").data
    assert d["property"]["units"] == 4 and d["property"]["occupied"] == 2
    assert d["property"]["occupancy_rate"] == 66.7  # 2 / 3 rentable (under_construction excluded)
    assert str(d["finance"]["revenue_ytd"]) == "1000.00" and str(d["finance"]["cash_position"]) == "1000.00"
    assert len(d["finance"]["monthly"]) == 12


def test_dashboard_hides_unlicensed_modules(org, api):
    from apps.core.models import ModuleEntitlement
    ModuleEntitlement.objects.filter(organization=org, module="accounting").update(enabled=False)
    d = api.get("/api/v1/dashboard/summary/").data
    assert "finance" not in d and "property" in d


def test_dashboard_is_per_organization(org, org2, api, api2):
    Property.objects.create(organization=org, code="P", name="P", kind="mall")
    assert api.get("/api/v1/dashboard/summary/").data["property"]["properties"] == 1
    assert api2.get("/api/v1/dashboard/summary/").data["property"]["properties"] == 0
