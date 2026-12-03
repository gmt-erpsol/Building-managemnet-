from datetime import date
from decimal import Decimal

import pytest

from apps.accounting import services as acc
from apps.construction import services as cs
from apps.construction.models import Project
from apps.core.exceptions import DomainError
from apps.properties.models import Floor, Unit

D = Decimal
ON = date(2026, 3, 10)


def tb(org, code, side):
    row = next((r for r in acc.trial_balance(org)["rows"] if r["code"] == code), None)
    return row[side] if row else D("0")


@pytest.fixture
def project(org, mall):
    p = Project.objects.create(organization=org, code="VE-1", name="Floor 1 expansion", property=mall.property, building=mall.building,
                               kind="vertical_expansion", budget=D("100000"))
    return cs.start_project(p)


def test_costs_only_on_active_projects(org, mall):
    p = Project.objects.create(organization=org, code="X", name="x", property=mall.property, budget=D("10"))
    with pytest.raises(DomainError, match="active"):
        cs.record_cost(p, ON, "cement", 5)


def test_cost_posts_to_wip_with_retention(org, project):
    cs.record_cost(project, ON, "Contractor stage 1", 40000, category="contractor", retention_percent=10)
    assert tb(org, "1300", "debit") == D("40000.00")
    assert tb(org, "2000", "credit") == D("36000.00") and tb(org, "2400", "credit") == D("4000.00")
    assert acc.trial_balance(org)["balanced"]


def test_cash_settled_cost_and_noncapital_cost(org, project):
    cs.record_cost(project, ON, "Site labour", 1000, settled_by="cash")
    cs.record_cost(project, ON, "Permit fees", 500, capitalizable=False, settled_by="bank")
    assert tb(org, "1000", "credit") == D("1000.00") and tb(org, "5400", "debit") == D("500.00") and tb(org, "1010", "credit") == D("500.00")
    with pytest.raises(DomainError, match="Retention"):
        cs.record_cost(project, ON, "x", 10, settled_by="cash", retention_percent=5)


def test_budget_is_enforced_unless_overrun_allowed(org, project):
    cs.record_cost(project, ON, "Stage 1", 90000)
    with pytest.raises(DomainError, match="budget"):
        cs.record_cost(project, ON, "Stage 2", 20000)
    Project.objects.filter(pk=project.pk).update(allow_overrun=True)
    project.refresh_from_db()
    cs.record_cost(project, ON, "Stage 2", 20000)
    assert cs.summary(project)["over_budget"] is True


def test_progress_cannot_go_backwards_and_completion_needs_100(org, project):
    cs.record_progress(project, ON, 40)
    with pytest.raises(DomainError, match="backwards"):
        cs.record_progress(project, ON, 30)
    with pytest.raises(DomainError, match="100%"):
        cs.complete_project(project)
    cs.record_progress(project, ON, 100)
    assert cs.complete_project(project).status == "completed"


def _finish(project):
    cs.record_cost(project, ON, "Build", 60000)
    cs.record_cost(project, ON, "Permit", 2000, capitalizable=False)
    cs.record_progress(project, ON, 100)
    return cs.complete_project(project)


def test_capitalization_moves_only_capital_costs(org, project):
    p = _finish(project)
    cs.capitalize(p, ON)
    p.refresh_from_db()
    assert p.status == "capitalized" and p.capitalized_amount == D("60000.00")
    assert tb(org, "1400", "debit") == D("60000.00") and tb(org, "1300", "debit") == tb(org, "1300", "credit")
    with pytest.raises(DomainError):
        cs.capitalize(p, ON)


def test_capitalize_requires_completion(org, project):
    cs.record_cost(project, ON, "Build", 100)
    with pytest.raises(DomainError):
        cs.capitalize(project, ON)


def test_handover_creates_floor_and_units_only_after_completion(org, project, mall):
    units = [{"code": "F1-01", "area_sqm": 80, "base_rate_per_sqm": 120}, {"code": "F1-02", "area_sqm": 60}]
    with pytest.raises(DomainError, match="Complete"):
        cs.handover_floor(project, 1, "First floor", "retail", units)
    p = _finish(project)
    f = cs.handover_floor(p, 1, "First floor", "retail", units)
    assert f.level == 1 and f.status == "operational" and Unit.objects.filter(floor=f, status="available").count() == 2
    with pytest.raises(DomainError):
        cs.handover_floor(p, 1, "again", "retail", units)  # floor already operational


def test_handover_activates_a_planned_floor_and_checks_units(org, project, mall):
    p = _finish(project)
    Floor.objects.create(organization=org, building=mall.building, level=2, name="Future", intended_usage="future", status="planned")
    with pytest.raises(DomainError, match="unique"):
        cs.handover_floor(p, 2, "", "office", [{"code": "A", "area_sqm": 1}, {"code": "A", "area_sqm": 1}])
    with pytest.raises(DomainError, match="area"):
        cs.handover_floor(p, 2, "", "office", [{"code": "A", "area_sqm": 0}])
    f = cs.handover_floor(p, 2, "Second", "office", [{"code": "B", "area_sqm": 10}])
    assert f.status == "operational" and f.intended_usage == "office"


def test_project_details_can_be_edited_and_dates_are_checked(org, project, api):
    """Batch 49: name, code, dates and notes can be changed after saving; an end date before the start date is refused."""
    url = f"/api/v1/construction/projects/{project.id}/"
    bad = api.patch(url, {"start_date": "2026-06-01", "planned_end": "2026-05-01"}, format="json")
    assert bad.status_code == 400
    ok = api.patch(url, {"name": "Renamed", "start_date": "2026-05-01", "planned_end": "2026-12-01"}, format="json")
    assert ok.status_code == 200 and ok.data["name"] == "Renamed" and str(ok.data["planned_end"]) == "2026-12-01"
