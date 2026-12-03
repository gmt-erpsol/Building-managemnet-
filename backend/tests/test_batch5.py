import io
import json
import urllib.error
from datetime import date
from decimal import Decimal

import pytest

from apps.accounting import services as acc
from apps.core.exceptions import DomainError
from apps.core.models import Role, User
from apps.procurement import services as ps
from apps.procurement.models import StockItem
from apps.sms import providers
from conftest import client_for, make_user

D = Decimal
ON = date(2026, 3, 10)


def post(c, url, body=None):
    return c.post(url, body or {}, format="json")


# ---------------- user administration ----------------
def test_admin_creates_user_with_role_and_user_can_log_in(api, org):
    r = post(api, "/api/v1/users/", {"username": "sara", "password": "Str0ng-Pass-9371", "role": "accountant", "first_name": "Sara"})
    assert r.status_code == 201, r.data
    u = User.objects.get(username="sara")
    assert u.organization_id == org.id and u.role == Role.ACCOUNTANT and u.check_password("Str0ng-Pass-9371")
    assert api.get("/api/v1/users/roles/").data and all(x["value"] not in ("tenant", "hotel_guest") for x in api.get("/api/v1/users/roles/").data)
    tok = client_for(u).get("/api/v1/me/")
    assert tok.status_code == 200 and tok.data["role"] == "accountant"


def test_only_company_admin_manages_users_and_orgs_are_isolated(api, api2, org, org2):
    cashier = client_for(make_user(org, Role.CASHIER, "cash1"))
    assert cashier.get("/api/v1/users/").status_code == 403
    assert post(cashier, "/api/v1/users/", {"username": "x", "password": "Str0ng-Pass-9371", "role": "cashier"}).status_code == 403
    post(api, "/api/v1/users/", {"username": "only_a", "password": "Str0ng-Pass-9371", "role": "cashier"})
    names = [u["username"] for u in api2.get("/api/v1/users/").data["results"]]
    assert "only_a" not in names and "admin_b" in names
    uid = User.objects.get(username="only_a").id
    assert api2.patch(f"/api/v1/users/{uid}/", {"role": "auditor"}, format="json").status_code == 404


def test_user_validation_rules(api, org):
    base = {"username": "bob", "password": "Str0ng-Pass-9371", "role": "cashier"}
    assert post(api, "/api/v1/users/", {**base, "password": ""}).status_code == 400  # a password must be entered (no other rule)
    assert post(api, "/api/v1/users/", {**base, "role": "tenant"}).status_code == 400  # portal role not allowed here
    assert post(api, "/api/v1/users/", {**base, "role": "nonsense"}).status_code == 400
    assert post(api, "/api/v1/users/", base).status_code == 201
    assert post(api, "/api/v1/users/", {**base, "username": "BOB"}).status_code == 400  # duplicate, case-insensitive


def test_cannot_lock_yourself_out_or_remove_last_admin(api, admin, org):
    assert api.patch(f"/api/v1/users/{admin.id}/", {"role": "cashier"}, format="json").status_code == 400
    assert api.patch(f"/api/v1/users/{admin.id}/", {"is_active": False}, format="json").status_code == 400
    other = make_user(org, Role.COMPANY_ADMIN, "admin_two")
    # another admin may demote the first one, but then the last one is protected
    c2 = client_for(other)
    assert c2.patch(f"/api/v1/users/{admin.id}/", {"role": "cashier"}, format="json").status_code == 200
    assert c2.patch(f"/api/v1/users/{other.id}/", {"is_active": False}, format="json").status_code == 400


def test_deactivate_reset_password_and_update(api, org):
    u = make_user(org, Role.CASHIER, "temp1")
    assert api.patch(f"/api/v1/users/{u.id}/", {"is_active": False, "first_name": "Tem"}, format="json").data["is_active"] is False
    u.refresh_from_db()
    assert not u.is_active and u.first_name == "Tem"
    assert post(api, f"/api/v1/users/{u.id}/set-password/", {"password": ""}).status_code == 400
    assert post(api, f"/api/v1/users/{u.id}/set-password/", {"password": "Another-Str0ng-5512"}).status_code == 200
    u.refresh_from_db()
    assert u.check_password("Another-Str0ng-5512")
    assert api.patch(f"/api/v1/users/{u.id}/", {"role": "auditor"}, format="json").data["role"] == "auditor"


# ---------------- stock entry ----------------
def net(org, code):
    r = next((x for x in acc.trial_balance(org)["rows"] if x["code"] == code), None)
    return r["debit"] - r["credit"] if r else D("0")


@pytest.fixture
def item(org):
    return StockItem.objects.create(organization=org, code="PAINT", name="Paint", uom="drum")


def test_opening_stock_and_count_gain_keep_ledger_equal_to_stock(org, item):
    ps.stock_in(item, 10, "100", ON, "opening", "Opening count")
    item.refresh_from_db()
    assert item.qty_on_hand == D("10") and item.stock_value == D("1000.00")
    assert net(org, "1200") == D("1000.00") and net(org, "3100") == D("-1000.00")  # credit retained earnings
    ps.stock_in(item, 2, None, ON, "gain", "Found in store")  # at current average cost 100
    item.refresh_from_db()
    assert item.qty_on_hand == D("12") and item.stock_value == D("1200.00")
    assert ps.stock_valuation(org)["total_value"] == net(org, "1200") == D("1200.00")
    assert acc.trial_balance(org)["balanced"]
    ps.stock_in(item, 10, "130", ON, "opening")  # weighted average now (1200+1300)/22
    item.refresh_from_db()
    assert item.avg_cost == pytest.approx(D("2500") / D("22"), abs=D("0.0001"))


def test_stock_in_validations(org, item):
    with pytest.raises(DomainError):
        ps.stock_in(item, 0, "5", ON)
    with pytest.raises(DomainError):
        ps.stock_in(item, 1, None, ON, "opening")  # opening needs a cost
    with pytest.raises(DomainError):
        ps.stock_in(item, 1, None, ON, "gain")  # nothing on hand to average
    with pytest.raises(DomainError):
        ps.stock_in(item, 1, "-5", ON)
    with pytest.raises(DomainError):
        ps.stock_in(item, 1, "5", ON, "bogus")


def test_stock_in_over_api_and_roles(api, org, item):
    r = post(api, f"/api/v1/procurement/items/{item.id}/stock-in/", {"qty": "5", "unit_cost": "20", "kind": "opening", "date": "2026-03-10", "reason": "Start"})
    assert r.status_code == 200 and D(str(r.data["stock_value"])) == D("100.00")
    store = client_for(make_user(org, Role.STOREKEEPER, "store9"))
    assert post(store, f"/api/v1/procurement/items/{item.id}/stock-in/", {"qty": "1", "unit_cost": "20", "kind": "opening"}).status_code == 400  # finance only
    assert post(store, f"/api/v1/procurement/items/{item.id}/stock-in/", {"qty": "1", "kind": "gain", "date": "2026-03-10"}).status_code == 200
    cashier = client_for(make_user(org, Role.CASHIER, "cash9"))
    assert post(cashier, f"/api/v1/procurement/items/{item.id}/stock-in/", {"qty": "1", "unit_cost": "1"}).status_code == 403


# ---------------- SMS gateway adapter ----------------
class FakeResp:
    def __init__(self, status=200, text='{"id": "abc123"}'):
        self.status, self._t = status, text

    def read(self, n=-1):
        return self._t.encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def gw(monkeypatch, settings):
    settings.SMS_PROVIDER = "http"
    for k, v in {"SMS_GATEWAY_URL": "https://gw.example.com/send", "SMS_GATEWAY_TOKEN": "tok", "SMS_GATEWAY_SENDER": "TVOX"}.items():
        monkeypatch.setenv(k, v)
    seen = {}

    def fake(req, timeout=0):
        seen["req"], seen["timeout"] = req, timeout
        return seen.get("resp") or FakeResp()
    monkeypatch.setattr(providers.urllib.request, "urlopen", fake)
    return seen


def test_http_provider_sends_templated_json_and_returns_reference(gw):
    ref = providers.get_provider().send("0911223344", "Hello")
    req = gw["req"]
    assert ref == "abc123" and req.full_url == "https://gw.example.com/send" and req.get_method() == "POST"
    assert json.loads(req.data) == {"to": "0911223344", "message": "Hello", "from": "TVOX"}
    assert req.get_header("Authorization") == "Bearer tok" and req.get_header("Content-type") == "application/json"


def test_http_provider_form_get_and_custom_templates(gw, monkeypatch):
    monkeypatch.setenv("SMS_GATEWAY_FORMAT", "form")
    monkeypatch.setenv("SMS_GATEWAY_BODY", '{"msisdn":"{to}","text":"{message}","key":"{token}"}')
    monkeypatch.setenv("SMS_GATEWAY_HEADERS", "{}")
    providers.get_provider().send("0911", "Hi there")
    assert gw["req"].data == b"msisdn=0911&text=Hi+there&key=tok"
    monkeypatch.setenv("SMS_GATEWAY_METHOD", "GET")
    monkeypatch.setenv("SMS_GATEWAY_FORMAT", "query")
    providers.get_provider().send("0911", "Hi")
    assert gw["req"].data is None and gw["req"].full_url.startswith("https://gw.example.com/send?msisdn=0911&text=Hi")


def test_http_provider_errors_are_clear(gw, monkeypatch):
    gw["resp"] = FakeResp(200, "ERROR: bad number")
    monkeypatch.setenv("SMS_GATEWAY_SUCCESS_MATCH", "OK")
    with pytest.raises(RuntimeError, match="expected text"):
        providers.get_provider().send("0911", "x")
    monkeypatch.delenv("SMS_GATEWAY_SUCCESS_MATCH")

    def boom(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b"bad key"))
    monkeypatch.setattr(providers.urllib.request, "urlopen", boom)
    with pytest.raises(RuntimeError, match="HTTP 401"):
        providers.get_provider().send("0911", "x")


def test_http_provider_refuses_bad_configuration(settings, monkeypatch):
    settings.SMS_PROVIDER = "http"
    monkeypatch.delenv("SMS_GATEWAY_URL", raising=False)
    with pytest.raises(DomainError, match="SMS_GATEWAY_URL"):
        providers.get_provider()
    monkeypatch.setenv("SMS_GATEWAY_URL", "https://x.example.com")
    monkeypatch.setenv("SMS_GATEWAY_BODY", "not json")
    with pytest.raises(DomainError, match="not valid JSON"):
        providers.get_provider()


def test_failed_gateway_is_recorded_not_lost_and_status_endpoint_hides_secrets(api, org, gw, monkeypatch):
    def boom(req, timeout=0):
        raise OSError("network down")
    monkeypatch.setattr(providers.urllib.request, "urlopen", boom)
    r = post(api, "/api/v1/sms/messages/send/", {"to": "0911223344", "body": "Test"})
    assert r.status_code == 201 and r.data["status"] == "failed" and "unreachable" in r.data["error"] and r.data["provider"] == "http"
    st = api.get("/api/v1/sms/messages/status/").data
    assert st["provider"] == "http" and st["ready"] is True and "tok" not in json.dumps(st) and st["gateway_host"] == "gw.example.com"


def test_status_in_mock_mode(api, settings):
    settings.SMS_PROVIDER = "mock"
    st = api.get("/api/v1/sms/messages/status/").data
    assert st["provider"] == "mock" and st["live"] is False


# ---------------- daily job ----------------
def test_daily_job_runs_penalties_and_preventive_without_error(org, mall, vat):
    from apps.core.tasks import run_daily_for_all
    from apps.maintenance.models import PreventiveTask
    PreventiveTask.objects.create(organization=org, property=mall.property, title="Lift check", category="lift", every_days=30, next_due=date(2026, 3, 1))
    out = run_daily_for_all(date(2026, 3, 5))
    assert out["alpha"]["preventive_orders"] == 1 and out["alpha"]["penalties"] == 0
    assert run_daily_for_all(date(2026, 3, 5))["alpha"]["preventive_orders"] == 0  # idempotent
