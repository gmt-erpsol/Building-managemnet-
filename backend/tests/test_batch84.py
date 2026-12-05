"""Batch 84: more approval cases (built-in, manual and the company's own) and requests opened by hand."""
from apps.core.models import ApprovalRequest, Role
from conftest import client_for, make_user

BASE = "/api/v1/sysadmin"


def _events(api):
    return {e["value"]: e for e in api.get(BASE + "/workflows/events/").data}


def test_many_cases_are_installed_for_every_company(org, api):
    ev = _events(api)
    for code in ("po.approve", "supplier.bill", "hotel.discount", "general.payment", "invoice.void", "invoice.credit_note", "penalty.waive",
                 "payroll.approve", "asset.dispose", "manual.rent_discount", "manual.hire", "manual.petty_cash"):
        assert code in ev, code
    assert ev["invoice.void"]["automatic"] is True and ev["manual.refund"]["automatic"] is False
    assert len(ev) >= 35


def test_company_can_add_its_own_case_and_use_it_in_a_workflow(org, api, org2, api2):
    r = api.post(BASE + "/approval-cases/", {"name": "Approve a staff loan", "module": "hr"}, format="json")
    assert r.status_code == 201, r.data
    code = r.data["code"]
    assert code.startswith("custom.") and code in _events(api) and code not in _events(api2)         # only this company sees it
    assert api.post(BASE + "/approval-cases/", {"name": "x"}, format="json").status_code == 400       # name too short
    assert api.post(BASE + "/workflows/", {"name": "Loans", "event": code, "min_amount": 0, "approver_role": "finance_manager"}, format="json").status_code == 201
    # a case in use cannot be deleted, only switched off
    assert api.delete(f"{BASE}/approval-cases/{r.data['id']}/").status_code == 400
    assert api.patch(f"{BASE}/approval-cases/{r.data['id']}/", {"is_active": False}, format="json").status_code == 200
    assert code not in _events(api)


def test_a_manual_request_follows_the_workflow_and_is_closed_by_the_requester(org, api):
    staff, fm = make_user(org, Role.ACCOUNTANT, "acc_m"), make_user(org, Role.FINANCE_MANAGER, "fm_m")
    a, f = client_for(staff), client_for(fm)
    body = {"event": "manual.rent_discount", "amount": "5000", "summary": "10% off for Shop 12 for three months"}
    assert a.post("/api/v1/approvals/new/", body, format="json").status_code == 400                    # nobody is set to approve it yet
    api.post(BASE + "/workflows/", {"name": "Rent discounts", "event": "manual.rent_discount", "min_amount": 1000, "approver_role": "finance_manager"}, format="json")
    assert a.post("/api/v1/approvals/new/", dict(body, summary=""), format="json").status_code == 400  # needs a description
    assert a.post("/api/v1/approvals/new/", dict(body, event="invoice.void"), format="json").status_code == 400   # automatic cases are not opened by hand
    r = a.post("/api/v1/approvals/new/", body, format="json")
    assert r.status_code == 201 and r.data["status"] == "pending"
    rid = r.data["id"]
    assert any(c["value"] == "manual.rent_discount" for c in a.get("/api/v1/approvals/cases/").data)
    assert a.post(f"/api/v1/approvals/{rid}/done/", {}, format="json").status_code == 400             # not approved yet
    assert f.post(f"/api/v1/approvals/{rid}/approve/", {"note": "ok"}, format="json").status_code == 200
    assert f.post(f"/api/v1/approvals/{rid}/done/", {}, format="json").status_code == 400             # only the requester closes it
    assert a.post(f"/api/v1/approvals/{rid}/done/", {}, format="json").status_code == 200
    assert ApprovalRequest.objects.get(pk=rid).status == "used"

