"""Batch 13: generate / clear demo data from System Administration."""
import pytest

from apps.accounting import services as acc
from apps.core.models import AuditLog, Organization, Role, User
from apps.accounting.models import Account, FiscalYear
from conftest import client_for, make_user

URL = "/api/v1/sysadmin/demo/"


def test_status_of_an_empty_company(api):
    r = api.get(URL)
    assert r.status_code == 200
    assert r.data["can_generate"] is True and r.data["can_clear"] is False and r.data["confirm_text"] == "CLEAR DEMO DATA"


def test_generate_then_clear_round_trip(org, admin, api):
    r = api.post(URL, {"action": "generate"}, format="json")
    assert r.status_code == 200, r.data
    org.refresh_from_db()
    assert org.is_demo and r.data["has_data"] and r.data["counts"]["building"] > 0
    assert acc.trial_balance(org)["balanced"]
    assert User.objects.filter(organization=org, username__startswith="finance").exists()
    assert api.post(URL, {"action": "generate"}, format="json").status_code == 400          # not twice
    assert api.post(URL, {"action": "clear", "confirm": "nope"}, format="json").status_code == 400
    r = api.post(URL, {"action": "clear", "confirm": "CLEAR DEMO DATA"}, format="json")
    assert r.status_code == 200, r.data
    org.refresh_from_db()
    assert not org.is_demo and not r.data["has_data"] and all(v == 0 for v in r.data["counts"].values())
    assert User.objects.filter(pk=admin.pk).exists()                                        # the person clearing stays
    assert not User.objects.filter(organization=org, username__startswith="finance").exists()
    assert Account.objects.filter(organization=org).exists() and FiscalYear.objects.filter(organization=org).exists()
    assert acc.trial_balance(org)["balanced"]
    actions = set(AuditLog.objects.filter(organization=org).values_list("action", flat=True))
    assert {"demo.generate", "demo.clear"} <= actions


def test_a_real_company_with_data_can_never_be_cleared_or_filled(org, api, mall):
    from apps.properties.models import Building
    assert api.post(URL, {"action": "generate"}, format="json").status_code == 400
    assert api.post(URL, {"action": "clear", "confirm": "CLEAR DEMO DATA"}, format="json").status_code == 400
    assert Building.objects.filter(organization=org).count() == 1 and not org.is_demo


def test_only_the_company_admin_may_use_it(org):
    cashier = make_user(org, Role.CASHIER, "cash_demo")
    c = client_for(cashier)
    assert c.get(URL).status_code == 403
    assert c.post(URL, {"action": "generate"}, format="json").status_code == 403
