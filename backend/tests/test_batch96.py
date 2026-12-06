"""Batch 96: demo cafe / restaurant / requests data."""
import pytest
from django.core.management import call_command

pytestmark = pytest.mark.django_db


def _demo(org):
    org.is_demo = True
    org.save(update_fields=["is_demo"])


def test_seed_needs_a_building(org):
    _demo(org)
    call_command("seed_demo_fnb")                     # nothing to attach the outlets to: skipped quietly, no error
    from apps.hotel.models import Outlet
    assert not Outlet.objects.filter(organization=org).exists()


def test_seed_fills_demo_company_and_is_idempotent(org, hotel, admin):
    from apps.fnb.models import FnbOrder, LeaseFnbTerms, MenuItem, OutletShift
    from apps.hotel.models import Outlet
    from apps.reqs.models import Request
    _demo(org)
    call_command("seed_demo_fnb")
    outs = Outlet.objects.filter(organization=org, code__in=["DCAFE", "DREST"])
    assert outs.count() == 2
    assert MenuItem.objects.filter(organization=org).count() >= 20
    assert FnbOrder.objects.filter(organization=org, status="paid").count() > 20
    assert OutletShift.objects.filter(organization=org, closed_at__isnull=True).count() == 2       # live shifts for the till screen
    assert FnbOrder.objects.filter(organization=org, status="open").exists()                        # live order on the kitchen screen
    assert Request.objects.filter(organization=org).count() >= 8
    assert set(Request.objects.filter(organization=org).values_list('status', flat=True)) >= {'rejected', 'cancelled'}
    n_orders, n_req = FnbOrder.objects.filter(organization=org).count(), Request.objects.filter(organization=org).count()
    call_command("seed_demo_fnb")
    assert FnbOrder.objects.filter(organization=org).count() == n_orders
    assert Request.objects.filter(organization=org).count() == n_req


def test_seed_leaves_real_companies_alone(org, hotel):
    from apps.hotel.models import Outlet
    call_command("seed_demo_fnb")                     # org is not flagged as demo
    assert not Outlet.objects.filter(organization=org, code="DCAFE").exists()


def test_tenant_outlet_when_a_lease_exists(org, hotel, active_lease, admin):
    from apps.fnb.models import LeaseFnbTerms, SalesDeclaration
    _demo(org)
    call_command("seed_demo_fnb")
    assert LeaseFnbTerms.objects.filter(organization=org).exists()
    assert SalesDeclaration.objects.filter(organization=org).count() >= 1


def test_sample_data_endpoint_only_for_demo_companies(org, hotel, admin, api):
    assert api.get("/api/v1/fnb/sample-data/").data["is_demo"] is False
    assert api.post("/api/v1/fnb/sample-data/", {}, format="json").status_code == 400
    _demo(org)
    r = api.post("/api/v1/fnb/sample-data/", {}, format="json")
    assert r.status_code == 200, r.data
    assert api.get("/api/v1/fnb/sample-data/").data["loaded"] is True
