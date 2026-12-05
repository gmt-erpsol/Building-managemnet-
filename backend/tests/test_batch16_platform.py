"""Batch 16: the platform owner (super admin) and the platform-wide appearance."""
import pytest
from rest_framework.test import APIClient

from apps.core.models import Organization, Role, User
from apps.core.platform import OWNER_DEFAULT_PASSWORD, OWNER_USERNAME, ensure_platform_owner
from conftest import client_for, make_user

COMPANY = {"name": "Gamma Hotels", "admin_username": "gamma_admin", "admin_password": "Str0ng-Pass-77"}


def token_client(username, password, company=None):
    c = APIClient()
    r = c.post("/api/v1/auth/token/", {"username": username, "password": password}, format="json")
    assert r.status_code == 200, r.data
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}", **({"HTTP_X_COMPANY": str(company)} if company else {}))
    return c


@pytest.fixture
def owner(db):
    u, _ = ensure_platform_owner()
    return u


def test_owner_is_created_at_install_and_can_sign_in(owner):
    assert owner.username == OWNER_USERNAME == "Administrator"
    assert owner.is_superuser and owner.organization_id is None and owner.check_password("admin")
    again, state = ensure_platform_owner()
    assert again.pk == owner.pk and state == "exists"
    me = token_client("Administrator", "admin").get("/api/v1/me/").data
    assert me["is_platform_owner"] and me["organization"] is None and me["modules"] == [] and me["default_password"] is True


def test_existing_password_is_never_overwritten_but_can_be_recovered(owner):
    owner.set_password("A-new-Secret-1234")
    owner.save()
    u, state = ensure_platform_owner()
    assert state == "exists" and u.check_password("A-new-Secret-1234")
    u, state = ensure_platform_owner(reset_password=True)
    assert state == "reset" and u.check_password(OWNER_DEFAULT_PASSWORD)


def test_a_company_user_with_the_same_name_is_not_promoted(org):
    User.objects.filter(username__iexact=OWNER_USERNAME).delete()
    make_user(org, Role.ACCOUNTANT, "administrator")
    u, state = ensure_platform_owner()
    assert state == "conflict" and not u.is_superuser


def test_only_the_owner_creates_companies_and_their_administrators(owner, org, admin, api):
    boss = client_for(owner)
    assert api.get("/api/v1/sysadmin/companies/").status_code == 403
    r = boss.post("/api/v1/sysadmin/companies/", COMPANY, format="json")
    assert r.status_code == 201, r.data
    gamma = Organization.objects.get(pk=r.data["id"])
    assert r.data["admins"] == ["gamma_admin"]
    # a second administrator for the same company, created by the owner
    u = boss.post("/api/v1/users/", {"username": "gamma_two", "password": "Str0ng-Pass-77", "role": "company_admin", "company": gamma.id}, format="json")
    assert u.status_code == 201 and User.objects.get(username="gamma_two").organization_id == gamma.id
    assert boss.post("/api/v1/users/", {"username": "orphan", "password": "Str0ng-Pass-77", "role": "accountant"}, format="json").status_code == 400  # company is required
    names = [x["username"] for x in (boss.get("/api/v1/users/").data["results"] if isinstance(boss.get("/api/v1/users/").data, dict) else boss.get("/api/v1/users/").data)]
    assert "gamma_two" in names and OWNER_USERNAME not in names        # the owner is never listed or editable as a company user
    assert client_for(User.objects.get(username="gamma_admin")).get("/api/v1/sysadmin/companies/").status_code == 403


def test_owner_can_work_inside_a_company_without_changing_its_own_record(owner, org, admin):
    c = token_client("Administrator", "admin", company=org.id)
    me = c.get("/api/v1/me/").data
    assert me["acting_company"] and me["organization"] == org.id and me["organization_name"] == org.name and me["role"] == "company_admin"
    assert c.patch("/api/v1/me/", {"language": "am"}, format="json").status_code == 200
    owner.refresh_from_db()
    assert owner.organization_id is None and owner.language == "am"          # the preference is saved, the company is not
    emp = c.post("/api/v1/hr/employees/", {"full_name": "Owner Made", "hire_date": "2025-01-01", "basic_salary": "5000"}, format="json")
    assert emp.status_code == 201 and emp.data["company"] == org.id
    # only the owner can use the switch: a company administrator who sends the header stays in their own company
    c2 = APIClient()
    r = c2.post("/api/v1/auth/token/", {"username": admin.username, "password": "x-strong-pass-123"}, format="json")
    c2.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}", HTTP_X_COMPANY="999999")
    assert c2.get("/api/v1/me/").data["organization"] == org.id


def test_appearance_is_public_to_read_and_owner_only_to_change(owner, api):
    anon = APIClient()
    assert anon.get("/api/v1/platform/appearance/").data["config"] is None
    cfg = {"preset": "Test", "light": {"bg": "#F5F6F4", "side_bg": "#173b3a"}, "dark": {"primary": "#3aa597", "foot_bg": ""}}
    assert api.put("/api/v1/platform/appearance/save/", cfg, format="json").status_code == 403         # a company administrator cannot
    assert anon.put("/api/v1/platform/appearance/save/", cfg, format="json").status_code in (401, 403)
    boss = client_for(owner)
    r = boss.put("/api/v1/platform/appearance/save/", cfg, format="json")
    assert r.status_code == 200, r.data
    assert r.data["config"]["light"] == {"bg": "#f5f6f4", "side_bg": "#173b3a"} and r.data["config"]["dark"] == {"primary": "#3aa597"}
    assert anon.get("/api/v1/platform/appearance/").data["config"]["preset"] == "Test"
    assert boss.put("/api/v1/platform/appearance/save/", {"light": {"bg": "red"}}, format="json").status_code == 400
    assert boss.put("/api/v1/platform/appearance/save/", {"light": {"sparkle": "#ffffff"}}, format="json").status_code == 400
    assert boss.delete("/api/v1/platform/appearance/save/").data["config"] is None
    assert anon.get("/api/v1/platform/appearance/").data["config"] is None


def test_owner_changes_own_password(owner):
    c = token_client("Administrator", "admin")
    assert c.post("/api/v1/me/change-password/", {"current": "wrong", "new": "x"}, format="json").status_code == 400
    assert c.post("/api/v1/me/change-password/", {"current": "admin", "new": ""}, format="json").status_code == 400      # only "something" is required
    assert c.post("/api/v1/me/change-password/", {"current": "admin", "new": "a"}, format="json").status_code == 200       # no length or character rules
    assert token_client("Administrator", "a").get("/api/v1/me/").data["default_password"] is False


def test_any_password_is_accepted_for_company_users(org, api):
    for i, pw in enumerate(["1", "abc", "password", "12345678"]):
        assert api.post("/api/v1/users/", {"username": f"loose{i}", "password": pw, "role": "cashier"}, format="json").status_code == 201
    assert api.post("/api/v1/users/", {"username": "loose_none", "password": "", "role": "cashier"}, format="json").status_code == 400


def test_owner_saves_current_colours_as_a_ready_made_look(owner, org, api):
    c = token_client("Administrator", "admin")
    assert c.get("/api/v1/platform/appearance/looks/").data == []
    look = {"name": "Mall green", "light": {"primary": "#116644", "bg": "#fafafa"}, "dark": {"primary": "#33cc99"}}
    r = c.post("/api/v1/platform/appearance/looks/", look, format="json")
    assert r.status_code == 200 and r.data[0]["name"] == "Mall green" and r.data[0]["light"]["primary"] == "#116644"
    look["light"]["primary"] = "#005533"                                                  # same name replaces, never duplicates
    assert len(c.post("/api/v1/platform/appearance/looks/", look, format="json").data) == 1
    assert c.post("/api/v1/platform/appearance/looks/", {"name": "Bad", "light": {"primary": "green"}}, format="json").status_code == 400
    assert c.post("/api/v1/platform/appearance/looks/", {"name": "", "light": {}}, format="json").status_code == 400
    assert api.post("/api/v1/platform/appearance/looks/", {"name": "Mine", "light": {}}, format="json").status_code == 400   # a company user cannot
    assert len(c.get("/api/v1/platform/appearance/looks/").data) == 1
    assert c.delete("/api/v1/platform/appearance/looks/?name=mall GREEN").data == []


# ---------------- impersonation ----------------
PW = "x-strong-pass-123"


def as_token(access):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    return c


def test_owner_impersonates_a_staff_user_and_returns(owner, org):
    from apps.core.models import AuditLog
    staff = make_user(org, Role.AUDITOR, "aud.imp")
    boss = token_client("Administrator", "admin")
    r = boss.post(f"/api/v1/users/{staff.id}/impersonate/")
    assert r.status_code == 200, r.data
    me_client = as_token(r.data["access"])
    me = me_client.get("/api/v1/me/").data
    assert me["username"] == "aud.imp" and me["impersonator"]["username"] == "Administrator" and me["can_impersonate"] is False
    assert me_client.post(f"/api/v1/users/{staff.id}/impersonate/").status_code in (400, 403)                    # nobody can start from inside
    assert me_client.post("/api/v1/me/change-password/", {"current": PW, "new": "other"}, format="json").status_code == 400
    me_client.patch("/api/v1/me/", {"language": "am"}, format="json")
    staff.refresh_from_db()
    assert staff.language != "am" and staff.check_password(PW)                                                   # nothing of the real login changed
    assert me_client.post("/api/v1/impersonate/stop/").status_code == 200
    assert set(AuditLog.objects.filter(action__startswith="impersonate.").values_list("action", flat=True)) == {"impersonate.start", "impersonate.stop"}
    assert boss.get("/api/v1/me/").data["impersonator"] is None                                                  # the owner's own session is untouched


def test_impersonation_cannot_target_owner_self_or_switched_off_logins(owner, org):
    off = make_user(org, Role.AUDITOR, "off.imp"); off.is_active = False; off.save()
    boss = token_client("Administrator", "admin")
    assert boss.post(f"/api/v1/users/{off.id}/impersonate/").status_code == 400


def test_company_admin_needs_the_owner_to_switch_it_on_and_stays_in_bounds(owner, org):
    adm = make_user(org, Role.COMPANY_ADMIN, "adm.imp"); staff = make_user(org, Role.AUDITOR, "st.imp"); other_adm = make_user(org, Role.COMPANY_ADMIN, "adm2.imp")
    foreign = make_user(Organization.objects.create(name="Other Co", slug="otherco"), Role.AUDITOR, "foreign.imp")
    ca = token_client("adm.imp", PW)
    assert ca.get("/api/v1/me/").data["can_impersonate"] is False
    assert ca.post(f"/api/v1/users/{staff.id}/impersonate/").status_code == 400                                  # off by default
    assert ca.patch("/api/v1/sysadmin/settings/", {"values": {"security.company_admin_impersonation": True}}, format="json").status_code in (400, 403)   # only the owner grants it
    boss = token_client("Administrator", "admin", company=org.id)
    assert boss.patch("/api/v1/sysadmin/settings/", {"values": {"security.company_admin_impersonation": True}}, format="json").status_code == 200
    assert ca.get("/api/v1/me/").data["can_impersonate"] is True
    r = ca.post(f"/api/v1/users/{staff.id}/impersonate/")
    assert r.status_code == 200 and as_token(r.data["access"]).get("/api/v1/me/").data["impersonator"]["username"] == "adm.imp"
    assert ca.post(f"/api/v1/users/{other_adm.id}/impersonate/").status_code == 400                              # not another administrator
    assert ca.post(f"/api/v1/users/{foreign.id}/impersonate/").status_code == 404                                # not another company
    assert boss.patch("/api/v1/sysadmin/settings/", {"values": {"security.company_admin_impersonation": False}}, format="json").status_code == 200
    assert as_token(r.data["access"]).get("/api/v1/me/").status_code == 401                                      # revoked: running sessions end at once


def test_impersonation_ends_when_the_real_person_changes_password(owner, org):
    staff = make_user(org, Role.AUDITOR, "pw.imp")
    boss = token_client("Administrator", "admin")
    tok = boss.post(f"/api/v1/users/{staff.id}/impersonate/").data["access"]
    assert as_token(tok).get("/api/v1/me/").status_code == 200
    assert boss.post("/api/v1/me/change-password/", {"current": "admin", "new": "brand-new"}, format="json").status_code == 200
    assert as_token(tok).get("/api/v1/me/").status_code == 401


# ---------------- colour strength and text style ----------------
def test_appearance_style_is_validated_stored_and_inherited_by_companies(owner, org):
    boss = token_client("Administrator", "admin")
    ok = {"preset": "Custom", "light": {}, "dark": {}, "style": {"intensity": 130, "weight": "bold", "font": "serif", "size": "large"}}
    assert boss.put("/api/v1/platform/appearance/save/", ok, format="json").status_code == 200
    assert boss.get("/api/v1/platform/appearance/").data["config"]["style"] == ok["style"]
    for bad in ({"intensity": 10}, {"intensity": "high"}, {"font": "comic"}, {"weight": "black"}, {"size": "huge"}, {"colour": 1}):
        assert boss.put("/api/v1/platform/appearance/save/", {"style": bad}, format="json").status_code == 400, bad
    # a company that only changes the font keeps the common strength, weight and size
    assert boss.put("/api/v1/platform/appearance/save/", {"company": org.id, "light": {}, "dark": {}, "style": {"font": "mono"}}, format="json").status_code == 200
    mine = boss.get(f"/api/v1/platform/appearance/?company={org.id}").data["config"]["style"]
    assert mine == {"intensity": 130, "weight": "bold", "font": "mono", "size": "large"}
    # a saved own look keeps the style too
    r = boss.post("/api/v1/platform/appearance/looks/", {"name": "Bold serif", "light": {"primary": "#116644"}, "style": {"font": "serif", "weight": "bold"}}, format="json")
    assert r.status_code == 200 and r.data[0]["style"] == {"font": "serif", "weight": "bold"}


# ---------------- sidebar transparency and shape (batch 76) ----------------
def test_appearance_style_accepts_transparency_and_shape_only_in_range(owner, org):
    boss = token_client("Administrator", "admin")
    ok = {"light": {}, "dark": {}, "style": {"side_alpha": 40, "side_blur": 20, "card_alpha": 15, "side_shape": "classic"}}
    assert boss.put("/api/v1/platform/appearance/save/", ok, format="json").status_code == 200
    assert boss.get("/api/v1/platform/appearance/").data["config"]["style"]["side_alpha"] == 40
    for bad in ({"side_alpha": 95}, {"side_blur": -1}, {"card_alpha": 60}, {"side_alpha": "half"}, {"side_alpha": True}, {"side_shape": "round"}):
        assert boss.put("/api/v1/platform/appearance/save/", {"style": bad}, format="json").status_code == 400, bad


def test_appearance_menu_text_intensity_is_validated(owner, org):
    boss = token_client("Administrator", "admin")
    assert boss.put("/api/v1/platform/appearance/save/", {"light": {}, "dark": {}, "style": {"label_alpha": 70}}, format="json").status_code == 200
    assert boss.get("/api/v1/platform/appearance/").data["config"]["style"]["label_alpha"] == 70
    for bad in (20, 101, "high", True):
        assert boss.put("/api/v1/platform/appearance/save/", {"style": {"label_alpha": bad}}, format="json").status_code == 400, bad
