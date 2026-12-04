import io
from datetime import date
from decimal import Decimal

import pytest

from apps.accounting import services as acc
from apps.assets import services as asv
from apps.billing import services as bill
from apps.construction import services as cs
from apps.construction.models import Project
from apps.core.exceptions import DomainError
from apps.core.models import Role
from apps.procurement import services as ps
from apps.procurement.models import Supplier
from conftest import client_for, make_user

D = Decimal
ON = date(2026, 3, 10)


def net(org, code, side="debit"):
    r = next((x for x in acc.trial_balance(org)["rows"] if x["code"] == code), None)
    if not r:
        return D("0")
    return r["debit"] - r["credit"] if side == "debit" else r["credit"] - r["debit"]


def post(c, url, body=None):
    return c.post(url, body or {}, format="json")


# ---------------- tax withheld by tenants ----------------
def invoice(org, tenant, amount="1000"):
    return bill.create_invoice(org=org, tenant=tenant, issue_date=ON, due_date=ON, lines=[{"description": "Rent", "amount": amount, "account_key": "rental_income"}], vat=False)


def test_tenant_withholding_splits_cash_and_prepaid_tax(org, tenant):
    inv = invoice(org, tenant)
    p = bill.record_payment(org=org, tenant=tenant, amount="1000", method="bank_transfer", date=ON, reference="B1", invoice=inv, withheld="20")
    inv.refresh_from_db()
    assert inv.status == "paid" and p.withheld == D("20.00")
    assert net(org, "1010") == D("980") and net(org, "1150") == D("20")
    assert net(org, "1110") == D("0")  # receivable fully cleared
    assert bill.tenant_statement(org, tenant)["closing_balance"] == 0
    s = bill.tenant_withholding_summary(org)
    assert s["total_withheld"] == D("20") and s["balance"] == D("20")
    assert acc.trial_balance(org)["balanced"]


def test_tenant_withholding_validation(org, tenant):
    inv = invoice(org, tenant)
    for w in ("-1", "1000", "1500"):
        with pytest.raises(DomainError):
            bill.record_payment(org=org, tenant=tenant, amount="1000", method="cash", date=ON, invoice=inv, withheld=w)
    with pytest.raises(DomainError, match="rent"):
        bill.record_payment(org=org, tenant=tenant, amount="1000", method="cash", date=ON, purpose="deposit", withheld="10")


def test_tenant_withholding_over_api(api, org, tenant):
    inv = invoice(org, tenant)
    r = post(api, "/api/v1/billing/payments/", {"tenant": tenant.id, "amount": "1000", "withheld": "20", "method": "bank_transfer", "reference": "X1", "date": "2026-03-10", "invoice": inv.id})
    assert r.status_code == 201 and D(str(r.data["withheld"])) == D("20")
    s = api.get("/api/v1/billing/tenant-withholding/").data
    assert D(str(s["balance"])) == D("20")


# ---------------- asset disposal ----------------
def opening_asset(org, code="G1"):
    return asv.register_asset(org, code, "Generator", "120000", 12, date(2026, 1, 1), opening=True)


def test_disposal_with_gain(org):
    a = opening_asset(org)
    asv.dispose_asset(a, date(2026, 4, 15), "95000", "bank_transfer", "SALE1")
    a.refresh_from_db()
    assert not a.is_active and a.accumulated == D("30000.00") and a.disposal_gain == D("5000.00")  # Jan-Mar booked, none for April
    assert net(org, "1400") == 0 and net(org, "1410") == 0 and net(org, "4950", "credit") == D("5000") and net(org, "1010") == D("95000")
    assert acc.trial_balance(org)["balanced"]
    assert asv.run_depreciation(org, date(2026, 12, 31))["entries"] == 0
    with pytest.raises(DomainError, match="already"):
        asv.dispose_asset(a, date(2026, 5, 1))


def test_disposal_with_loss_and_scrap(org):
    a = opening_asset(org)
    asv.dispose_asset(a, date(2026, 4, 15), "80000")
    assert net(org, "5960") == D("10000") and net(org, "1400") == 0
    b = opening_asset(org, "G2")
    asv.dispose_asset(b, date(2026, 3, 31), 0)  # scrapped: Jan, Feb depreciated; NBV 100000 written off
    b.refresh_from_db()
    assert b.disposal_gain == D("-100000.00") and net(org, "5960") == D("110000") and acc.trial_balance(org)["balanced"]


def test_disposal_validation_and_register_totals(org):
    a = opening_asset(org)
    with pytest.raises(DomainError):
        asv.dispose_asset(a, date(2025, 12, 1))
    with pytest.raises(DomainError):
        asv.dispose_asset(a, date(2026, 4, 1), "-5")
    asv.dispose_asset(a, date(2026, 4, 1), 1000)
    r = asv.register(org)
    assert r["total_cost"] == 0 and len(r["rows"]) == 1 and r["rows"][0]["active"] is False


def test_disposal_over_api(api, org):
    a = opening_asset(org)
    r = post(api, f"/api/v1/assets/{a.id}/dispose/", {"date": "2026-04-15", "proceeds": "95000", "method": "cash"})
    assert r.status_code == 200 and r.data["is_active"] is False and D(str(r.data["disposal_gain"])) == D("5000")
    assert net(org, "1000") == D("95000")
    cashier = client_for(make_user(org, Role.CASHIER, "cash8"))
    assert post(cashier, f"/api/v1/assets/{a.id}/dispose/", {}).status_code == 403


# ---------------- construction payments ----------------
@pytest.fixture
def project(org, mall):
    return cs.start_project(Project.objects.create(organization=org, code="C7", name="Annex", property=mall.property, building=mall.building, budget=D("100000")))


def test_pay_contractor_and_release_retention(org, project):
    c = cs.record_cost(project, ON, "Frame", 50000, category="contractor", retention_percent=10)
    assert c.payable_amount == D("45000.00") and c.retention_amount == D("5000.00") and c.outstanding == D("45000.00")
    assert net(org, "2000", "credit") == D("45000") and net(org, "2400", "credit") == D("5000")
    cs.pay_cost(c, 20000, "bank_transfer", ON, "P1")
    c.refresh_from_db()
    assert c.outstanding == D("25000.00") and net(org, "2000", "credit") == D("25000")
    with pytest.raises(DomainError, match="more than"):
        cs.pay_cost(c, "25000.01", "bank_transfer", ON)
    cs.pay_cost(c, 25000, "cash", ON)
    c.refresh_from_db()
    assert c.outstanding == 0 and net(org, "2000") == 0
    with pytest.raises(DomainError, match="more than"):
        cs.pay_cost(c, 1, "cash", ON)
    with pytest.raises(DomainError, match="held"):
        cs.release_retention(c, "5000.01", "bank_transfer", ON)
    cs.release_retention(c, 5000, "bank_transfer", ON)
    c.refresh_from_db()
    assert c.retention_held == 0 and net(org, "2400") == 0
    s = cs.summary(project)
    assert s["payable_outstanding"] == 0 and s["retention_held"] == 0 and s["by_category"]["contractor"] == D("50000.00")
    assert acc.trial_balance(org)["balanced"]


def test_cannot_pay_cash_costs_or_supplier_bill_costs_from_project(org, project):
    cash = cs.record_cost(project, ON, "Labour", 1000, settled_by="cash")
    with pytest.raises(DomainError, match="already paid"):
        cs.pay_cost(cash, 1, "cash", ON)
    sup = Supplier.objects.create(organization=org, name="Steel Co")
    ps.create_bill(org=org, supplier=sup, date=ON, due_date=ON, amount="5000", project=project)
    billed = project.costs.get(source="procurement")
    assert billed.outstanding == 0
    with pytest.raises(DomainError, match="Supplier Bills"):
        cs.pay_cost(billed, 1, "cash", ON)


def test_revise_budget_and_cancel(org, project):
    cs.record_cost(project, ON, "x", 30000, settled_by="bank")
    with pytest.raises(DomainError):
        cs.revise_budget(project, 20000, "cut")
    with pytest.raises(DomainError, match="reason"):
        cs.revise_budget(project, 150000, " ")
    p = cs.revise_budget(project, 150000, "Scope increased")
    assert p.budget == D("150000") and "Scope increased" in p.notes
    with pytest.raises(DomainError, match="recorded costs"):
        cs.cancel_project(project, "no")
    empty = Project.objects.create(organization=org, code="C8", name="Empty", property=project.property, budget=D("10"))
    assert cs.cancel_project(empty, "Not needed").status == "cancelled"


def test_construction_payments_over_api(api, org, project):
    r = post(api, f"/api/v1/construction/projects/{project.id}/cost/", {"description": "Frame", "amount": "10000", "retention_percent": "10", "date": "2026-03-10", "category": "contractor"})
    cid = r.data["id"]
    assert D(str(r.data["outstanding"])) == D("9000.00")
    assert post(api, f"/api/v1/construction/projects/{project.id}/pay-cost/", {"cost": cid, "amount": "9000", "date": "2026-03-11"}).status_code == 200
    assert post(api, f"/api/v1/construction/projects/{project.id}/release-retention/", {"cost": cid, "amount": "1000", "date": "2026-03-12"}).status_code == 200
    assert post(api, f"/api/v1/construction/projects/{project.id}/pay-cost/", {"cost": 999999, "amount": "1"}).status_code == 400
    assert api.patch(f"/api/v1/construction/projects/{project.id}/", {"budget": "5"}, format="json").status_code == 400  # must use revise-budget
    assert post(api, f"/api/v1/construction/projects/{project.id}/revise-budget/", {"budget": "200000", "reason": "More floors"}).status_code == 200
    cashier = client_for(make_user(org, Role.CASHIER, "cash11"))
    assert post(cashier, f"/api/v1/construction/projects/{project.id}/pay-cost/", {"cost": cid, "amount": "1"}).status_code == 403


# ---------------- exports ----------------
def seed_some_books(org, tenant):
    inv = invoice(org, tenant)
    bill.record_payment(org=org, tenant=tenant, amount="400", method="cash", date=ON, invoice=inv)
    asv.register_asset(org, "E1", "Lift", "60000", 60, date(2026, 1, 1), opening=True)
    return inv


def xlsx_rows(resp):
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(resp.content)).active
    return [[c.value for c in r] for r in ws.iter_rows()]


def test_excel_exports_match_the_reports(api, org, tenant):
    seed_some_books(org, tenant)
    r = api.get("/api/v1/export/trial-balance/?fmt=xlsx&as_of=2026-12-31")
    assert r.status_code == 200 and "spreadsheetml" in r["Content-Type"] and "attachment" in r["Content-Disposition"]
    rows = xlsx_rows(r)
    assert rows[0][0] == org.name and rows[1][0] == "Trial balance" and rows[4] == ["Code", "Account", "Debit", "Credit"]
    tb = acc.trial_balance(org, date(2026, 12, 31))
    assert rows[-1][1] == "Total" and rows[-1][2] == float(tb["total_debit"]) and rows[-1][3] == float(tb["total_credit"])
    ag = xlsx_rows(api.get("/api/v1/export/receivable-aging/?fmt=xlsx&as_of=2026-12-31"))
    assert ag[-1][0] == "Total" and ag[-1][-1] == 600.0
    reg = xlsx_rows(api.get("/api/v1/export/asset-register/?fmt=xlsx"))
    assert reg[5][1] == "Lift" and reg[-1][5] == 60000.0
    st = xlsx_rows(api.get(f"/api/v1/export/tenant-statement/?fmt=xlsx&tenant={tenant.id}"))
    assert st[-1][1] == "Closing balance" and st[-1][-1] == 600.0
    for k in ("income-statement", "balance-sheet", "invoices", "payables-aging", "stock"):
        assert api.get(f"/api/v1/export/{k}/?fmt=xlsx").status_code == 200, k


def test_pdf_exports_and_errors(api, org, tenant):
    seed_some_books(org, tenant)
    r = api.get("/api/v1/export/balance-sheet/?fmt=pdf")
    assert r.status_code == 200 and r.content[:4] == b"%PDF" and r["Content-Type"] == "application/pdf"
    assert api.get("/api/v1/export/receivable-aging/?fmt=pdf").content[:4] == b"%PDF"
    assert api.get("/api/v1/export/nonsense/").status_code == 400
    assert api.get("/api/v1/export/trial-balance/?fmt=docx").status_code == 400
    assert api.get("/api/v1/export/tenant-statement/?fmt=pdf").status_code == 400  # tenant required
    assert api.get("/api/v1/export/trial-balance/?as_of=garbage").status_code == 400


def test_export_requires_staff_login(org, tenant):
    from rest_framework.test import APIClient
    assert APIClient().get("/api/v1/export/trial-balance/").status_code in (401, 403)
    portal = make_user(org, Role.TENANT, "tenant_portal_x")
    assert client_for(portal).get("/api/v1/export/trial-balance/").status_code == 403
