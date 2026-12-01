"""Batch 14: documents attached to business records."""
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.core.models import Attachment, Role
from conftest import client_for, make_user, mk_tenant

URL = "/api/v1/attachments/"


def _file(name="licence.pdf", body=b"%PDF-1.4 test"):
    return SimpleUploadedFile(name, body, content_type="application/pdf")


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def test_attach_list_download_delete(org, api):
    t = mk_tenant(org)
    r = api.post(URL, {"target": "leasing.Tenant", "id": t.id, "file": _file(), "category": "Trade licence"}, format="multipart")
    assert r.status_code == 201, r.data
    aid = r.data["id"]
    assert api.get(URL, {"target": "leasing.Tenant", "id": t.id}).data[0]["name"] == "licence.pdf"
    d = api.get(f"/api/v1/attachments/{aid}/download/")
    assert d.status_code == 200 and b"".join(d.streaming_content) == b"%PDF-1.4 test"
    assert api.delete(f"/api/v1/attachments/{aid}/").status_code == 204
    assert api.get(URL, {"target": "leasing.Tenant", "id": t.id}).data == []


def test_bad_type_big_file_and_unknown_target_are_refused(org, api):
    t = mk_tenant(org)
    assert api.post(URL, {"target": "leasing.Tenant", "id": t.id, "file": _file("run.exe")}, format="multipart").status_code == 400
    assert api.post(URL, {"target": "leasing.Tenant", "id": t.id, "file": _file("big.pdf", b"x" * (10 * 1024 * 1024 + 1))}, format="multipart").status_code == 400
    assert api.post(URL, {"target": "core.User", "id": 1, "file": _file()}, format="multipart").status_code == 400


def test_documents_are_company_private(org, org2, api, api2):
    t = mk_tenant(org)
    a = api.post(URL, {"target": "leasing.Tenant", "id": t.id, "file": _file()}, format="multipart").data
    assert api2.get(URL, {"target": "leasing.Tenant", "id": t.id}).status_code == 400            # not their record
    assert api2.get(f"/api/v1/attachments/{a['id']}/download/").status_code == 400
    assert Attachment.objects.filter(organization=org).count() == 1


def test_company_profile_read_and_update(org, api):
    r = api.get("/api/v1/sysadmin/company/")
    assert r.status_code == 200 and r.data["name"] == "Alpha Malls"
    r = api.patch("/api/v1/sysadmin/company/", {"legal_name": "Alpha Malls PLC", "tin": "0001234567", "default_currency": "usd", "city": "Addis Ababa"}, format="json")
    assert r.status_code == 200 and r.data["default_currency"] == "USD" and r.data["tin"] == "0001234567"
    assert api.patch("/api/v1/sysadmin/company/", {"name": " "}, format="json").status_code == 400
    assert api.patch("/api/v1/sysadmin/company/", {"default_currency": "BIRR"}, format="json").status_code == 400
    from apps.core.models import AuditLog
    assert AuditLog.objects.filter(organization=org, action="company.update").exists()


def test_company_profile_is_admin_only(org):
    c = client_for(make_user(org, Role.CASHIER, "cash_co"))
    assert c.get("/api/v1/sysadmin/company/").status_code == 403
