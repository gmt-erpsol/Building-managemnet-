import pytest

from apps.core.exceptions import DomainError
from apps.properties import services
from apps.properties.models import Building, Floor, FloorReclassification, Property, Unit


@pytest.fixture
def tower(org):
    p = Property.objects.create(organization=org, code="M1", name="Bole Mall", kind="mall")
    b = Building.objects.create(organization=org, property=p, code="A", name="Block A")
    ground = Floor.objects.create(organization=org, building=b, level=0, name="Ground", intended_usage="retail")
    f2 = Floor.objects.create(organization=org, building=b, level=2, name="Second", intended_usage="office")
    f3 = Floor.objects.create(organization=org, building=b, level=3, name="Third", intended_usage="future",
                              status="planned")
    return b, ground, f2, f3


def test_building_can_mix_usage_types(tower):
    b, *_ = tower
    assert set(b.floors.values_list("intended_usage", flat=True)) == {"retail", "office", "future"}


def test_org_is_derived_from_parent(org, org2, tower):
    b, ground, *_ = tower
    u = Unit.objects.create(organization=org2, floor=ground, code="S1", area_sqm=20)  # wrong org passed
    assert u.organization_id == org.id


def test_reclassify_empty_floor_and_logs_history(admin, tower):
    _, _, f2, _ = tower
    services.reclassify_floor(f2, "hotel", admin, "Convert offices to hotel rooms")
    f2.refresh_from_db()
    assert f2.intended_usage == "hotel"
    assert FloorReclassification.objects.get(floor=f2).from_usage == "office"


def test_reclassify_blocked_while_tenants_present(admin, org, tower):
    _, ground, *_ = tower
    Unit.objects.create(organization=org, floor=ground, code="S1", area_sqm=20, status="occupied")
    with pytest.raises(DomainError, match="occupied"):
        services.reclassify_floor(ground, "office", admin, "x")
    ground.refresh_from_db()
    assert ground.intended_usage == "retail"


def test_reclassify_requires_reason(admin, tower):
    with pytest.raises(DomainError):
        services.reclassify_floor(tower[2], "hotel", admin, "  ")


def test_unit_code_unique_per_floor(org, tower):
    _, ground, *_ = tower
    Unit.objects.create(organization=org, floor=ground, code="S1", area_sqm=20)
    from django.db import IntegrityError, transaction
    with pytest.raises(IntegrityError), transaction.atomic():
        Unit.objects.create(organization=org, floor=ground, code="S1", area_sqm=30)


def test_stacking_plan_counts_statuses(org, tower):
    b, ground, *_ = tower
    Unit.objects.create(organization=org, floor=ground, code="S1", area_sqm=20, status="occupied")
    Unit.objects.create(organization=org, floor=ground, code="S2", area_sqm=25)
    plan = services.stacking_plan(b)
    g = next(f for f in plan["floors"] if f["level"] == 0)
    assert g["unit_status_counts"] == {"occupied": 1, "available": 1}
    assert [f["level"] for f in plan["floors"]] == [3, 2, 0]  # top to bottom
