from datetime import date
from decimal import Decimal

import pytest

from apps.accounting import services as acc
from apps.billing import services as bill
from apps.billing.models import Invoice, Penalty, PenaltyPolicy
from apps.core.exceptions import DomainError
from apps.core.models import ModuleEntitlement, Role
from apps.leasing import services as ls
from apps.portals import services as portals
from apps.sms import services as sms
from apps.sms.models import SmsMessage
from conftest import client_for, mk_lease, mk_tenant

D = Decimal


# ---------------------------------------------------------------- SMS
def test_mock_sms_is_recorded_and_validated(org):
    m = sms.send_sms(org, "0911 000 000", "Hello")
    assert m.status == "sent" and m.provider == "mock" and m.provider_ref.startswith("mock-")
    with pytest.raises(DomainError, match="valid phone"):
        sms.send_sms(org, "abc", "Hello")
    with pytest.raises(DomainError, match="required"):
        sms.send_sms(org, "0911000000", "  ")


def test_dedupe_key_prevents_double_send(org):
    assert sms.send_sms(org, "0911000000", "x", dedupe_key="k1") is not None
    assert sms.send_sms(org, "0911000000", "x", dedupe_key="k1") is None
    assert SmsMessage.objects.count() == 1


def test_unknown_provider_is_reported_not_faked(org, settings):
    settings.SMS_PROVIDER = "ethio-telecom"
    with pytest.raises(DomainError, match="not implemented"):
        sms.send_sms(org, "0911000000", "x")


def test_rent_reminders_once_per_period_and_skip_missing_phone(org, mall):
    t = mk_tenant(org, phone="0911000000")
    ls.activate_lease(mk_lease(org, t, mall.unit))
    bill.generate_invoices(org, date(2026, 1, 5))  # due 6 Jan
    assert sms.send_rent_reminders(org, date(2026, 1, 3))["sent"] == 1
    assert sms.send_rent_reminders(org, date(2026, 1, 3))["sent"] == 0
    assert sms.send_rent_reminders(org, date(2026, 1, 20))["sent"] == 1  # now overdue: a new reminder
    assert sms.send_rent_reminders(org, date(2026, 1, 21))["sent"] == 0  # same week
    t.phone = ""
    t.save()
    assert sms.send_rent_reminders(org, date(2026, 2, 20))["skipped_no_valid_phone"] == 1


# ---------------------------------------------------------------- penalties
def tb(org, code, side):
    row = next((r for r in acc.trial_balance(org)["rows"] if r["code"] == code), None)
    return row[side] if row else D("0")


def policy(org, **kw):
    d = dict(name="Late fee", grace_days=5, percent_per_period=D("2"), period_days=30, effective_from=date(2026, 1, 1))
    d.update(kw)
    return PenaltyPolicy.objects.create(organization=org, **d)


def test_no_policy_means_no_penalties(org, vat, active_lease):
    bill.generate_invoices(org, date(2026, 1, 5))
    r = bill.assess_penalties(org, date(2026, 6, 1))
    assert r["policy"] is None and Penalty.objects.count() == 0


def test_penalties_follow_policy_and_are_idempotent(org, vat, active_lease):
    bill.generate_invoices(org, date(2026, 1, 5))  # total 12075, due 6 Jan
    policy(org)
    assert bill.assess_penalties(org, date(2026, 1, 10))["penalties"] == 0  # inside grace (due+5 = 11 Jan)
    r = bill.assess_penalties(org, date(2026, 2, 20))  # 45 days late -> 40 beyond grace -> 2 periods
    assert r["penalties"] == 2
    pinv = Invoice.objects.get(number=r["invoices"][0])
    assert pinv.total == D("483.00") and pinv.lines.count() == 2  # 2 x 241.50, no VAT on penalties by default
    assert tb(org, "4700", "credit") == D("483.00") and acc.trial_balance(org)["balanced"]
    assert bill.assess_penalties(org, date(2026, 2, 20))["penalties"] == 0
    assert bill.assess_penalties(org, date(2026, 3, 30))["penalties"] == 1  # only period 3 is new
    assert not Penalty.objects.filter(invoice=pinv).exists()  # penalty invoices never earn penalties


def test_penalty_cap_and_vat_option(org, vat, active_lease):
    bill.generate_invoices(org, date(2026, 1, 5))
    policy(org, cap_percent=D("3"), vat_applicable=True)
    r = bill.assess_penalties(org, date(2026, 2, 20))
    amounts = sorted(Penalty.objects.values_list("amount", flat=True))
    assert amounts == [D("120.75"), D("241.50")]  # cap = 3% of 12075 = 362.25
    assert abs(Invoice.objects.get(number=r["invoices"][0]).tax_amount - D("54.34")) <= D("0.01")  # 15% of 362.25 (line-wise rounding)


def test_waive_penalty_issues_credit_note(org, vat, active_lease):
    bill.generate_invoices(org, date(2026, 1, 5))
    policy(org)
    bill.assess_penalties(org, date(2026, 2, 20))
    p = Penalty.objects.order_by("period_index").first()
    with pytest.raises(DomainError, match="reason"):
        bill.waive_penalty(p, " ", on=date(2026, 3, 1))
    bill.waive_penalty(p, "Bank holiday delay", on=date(2026, 3, 1))
    p.refresh_from_db(); p.penalty_invoice.refresh_from_db()
    assert p.waived and p.penalty_invoice.amount_paid == D("241.50")
    assert acc.trial_balance(org)["balanced"]
    with pytest.raises(DomainError, match="already"):
        bill.waive_penalty(p, "again", on=date(2026, 3, 1))


# ---------------------------------------------------------------- portals
def tenant_user(org, name, tenant, pw="Str0ng-portal-pass-1"):
    return portals.create_account(org, name, pw, tenant=tenant).user


def test_portal_account_rules(org, tenant):
    assert portals.create_account(org, "weak1", "", tenant=tenant).user.is_active        # an empty password makes a random temporary one
    portals.create_account(org, "tenant1", "Str0ng-portal-pass-1", tenant=tenant)
    with pytest.raises(DomainError, match="available"):
        portals.create_account(org, "tenant1", "Str0ng-portal-pass-1", tenant=tenant)
    with pytest.raises(DomainError, match="either"):
        portals.create_account(org, "none1", "Str0ng-portal-pass-1")


def test_tenant_sees_only_own_data_and_cannot_reach_staff_api(org, mall, vat):
    a, b = mk_tenant(org, "Tenant A"), mk_tenant(org, "Tenant B")
    ls.activate_lease(mk_lease(org, a, mall.unit))
    ls.activate_lease(mk_lease(org, b, mall.unit2))
    bill.generate_invoices(org, date(2026, 1, 5))
    ca = client_for(tenant_user(org, "ta", a))
    inv = ca.get("/api/v1/portal/invoices/").data
    assert len(inv) == 1 and inv[0]["tenant_name"] == "Tenant A"
    assert len(ca.get("/api/v1/portal/leases/").data) == 1
    assert ca.get("/api/v1/portal/statement/").data["closing_balance"] == D("12075.00")
    assert ca.get("/api/v1/billing/invoices/").status_code == 403 and ca.get("/api/v1/leasing/tenants/").status_code == 403
    assert ca.get("/api/v1/portal/stays/").data == []


def test_tenant_maintenance_request_only_for_own_unit(org, mall):
    a, b = mk_tenant(org, "Tenant A"), mk_tenant(org, "Tenant B")
    ls.activate_lease(mk_lease(org, a, mall.unit))
    ls.activate_lease(mk_lease(org, b, mall.unit2))
    ca = client_for(tenant_user(org, "ta", a))
    assert ca.post("/api/v1/portal/requests/", {"unit": mall.unit2.id, "title": "Light"}, format="json").status_code == 400
    r = ca.post("/api/v1/portal/requests/", {"unit": mall.unit.id, "title": "Light is broken"}, format="json")
    assert r.status_code == 201 and r.data["status"] == "open"
    assert len(ca.get("/api/v1/portal/requests/").data) == 1
    assert ca.post("/api/v1/portal/requests/", {"unit": mall.unit.id, "title": " "}, format="json").status_code == 400


def test_guest_portal_sees_own_stay_and_folio(org, hotel):
    from apps.hotel import services as hs
    from apps.hotel.models import Guest
    g1, g2 = Guest.objects.create(organization=org, full_name="G1"), Guest.objects.create(organization=org, full_name="G2")
    r1 = hs.create_reservation(hotel=hotel.hotel, guest=g1, room_type=hotel.rt, check_in=date(2026, 3, 10), check_out=date(2026, 3, 11))
    r2 = hs.create_reservation(hotel=hotel.hotel, guest=g2, room_type=hotel.rt, check_in=date(2026, 3, 10), check_out=date(2026, 3, 11))
    c = client_for(portals.create_account(org, "guest1", "Str0ng-portal-pass-1", guest=g1).user)
    assert [s["id"] for s in c.get("/api/v1/portal/stays/").data] == [r1.id]
    assert c.get(f"/api/v1/portal/folio/{r1.id}/").status_code == 200
    assert c.get(f"/api/v1/portal/folio/{r2.id}/").status_code == 400
    assert c.get("/api/v1/portal/invoices/").data == []


def test_portal_requires_licensed_module_and_active_account(org, tenant):
    u = tenant_user(org, "ta", tenant)
    c = client_for(u)
    assert c.get("/api/v1/portal/me/").status_code == 200
    ModuleEntitlement.objects.filter(organization=org, module="portals").update(enabled=False)
    assert c.get("/api/v1/portal/me/").status_code == 403


def test_staff_manage_portal_accounts_via_api(api, org, tenant, org2):
    r = api.post("/api/v1/portals/accounts/create/", {"username": "newtenant", "password": "Str0ng-portal-pass-1", "tenant": tenant.id}, format="json")
    assert r.status_code == 201 and r.data["subject"] == str(tenant)
    assert api.post(f"/api/v1/portals/accounts/{r.data['id']}/deactivate/").data["active"] is False
    cashier = client_for(__import__("conftest").make_user(org, Role.STOREKEEPER, "store7"))
    assert cashier.post("/api/v1/portals/accounts/create/", {"username": "zz", "password": "Str0ng-portal-pass-1", "tenant": tenant.id}, format="json").status_code == 403


def test_staff_can_reset_a_portal_password_and_the_tenant_can_sign_in(org, tenant, api):
    acct = portals.create_account(org, "tenantpw", "Str0ng-portal-pass-1", tenant=tenant)
    r = api.post(f"/api/v1/portals/accounts/{acct.id}/set-password/", {"password": "N3w-portal-pass-2"}, format="json")
    assert r.status_code == 200, r.data
    acct.user.refresh_from_db()
    assert acct.user.check_password("N3w-portal-pass-2") and not acct.user.check_password("Str0ng-portal-pass-1")
    assert api.post(f"/api/v1/portals/accounts/{acct.id}/set-password/", {"password": ""}, format="json").status_code == 400
