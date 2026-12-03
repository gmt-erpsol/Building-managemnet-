from datetime import date
from decimal import Decimal

import pytest

from apps.accounting import services as acc
from apps.assets import services as asv
from apps.assets.models import FixedAsset
from apps.construction import services as cs
from apps.construction.models import Project
from apps.core.exceptions import DomainError
from apps.core.models import Role
from apps.procurement import services as ps
from apps.procurement.models import StockItem, Supplier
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


@pytest.fixture
def supplier(org):
    return Supplier.objects.create(organization=org, name="Addis Hardware")


@pytest.fixture
def users(org):
    return make_user(org, Role.PROCUREMENT_OFFICER, "buyer6"), make_user(org, Role.FINANCE_MANAGER, "fm6")


@pytest.fixture
def cement(org):
    return StockItem.objects.create(organization=org, code="CEM", name="Cement", uom="bag")


# ---------------- input VAT ----------------
def test_direct_bill_with_input_vat_posts_three_lines(org, supplier):
    b = ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount="1150", input_vat="150", expense_key="utilities_expense")
    assert b.amount == D("1150") and b.input_vat == D("150") and b.balance == D("1150")
    assert net(org, "5000") == D("1000") and net(org, "2200") == D("150") and net(org, "2000", "credit") == D("1150")
    assert acc.trial_balance(org)["balanced"]


def test_input_vat_validation(org, supplier):
    for vat in ("-1", "1150", "2000"):
        with pytest.raises(DomainError):
            ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount="1150", input_vat=vat)


def test_po_bill_cap_applies_to_goods_excluding_vat(org, supplier, users, cement):
    buyer, boss = users
    po = ps.create_po(org=org, supplier=supplier, date=ON, user=buyer, lines=[{"item": cement, "qty": 100, "unit_price": "12.5"},
                                                                          {"description": "Delivery", "qty": 1, "unit_price": 800}])
    ps.approve_po(po, boss)
    ps.receive(po, [{"line": l, "qty": l.qty} for l in po.lines.all()], ON)
    with pytest.raises(DomainError, match="excluding VAT"):
        ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount="2400", input_vat="307.50", po=po)  # goods 2092.50 > 2050
    b = ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount="2357.50", input_vat="307.50", po=po)
    po.refresh_from_db()
    assert po.billed_value == D("2050.00") and b.balance == D("2357.50")
    assert net(org, "2300") == 0 and net(org, "2200") == D("307.50") and net(org, "2000", "credit") == D("2357.50")
    assert acc.trial_balance(org)["balanced"]


def test_project_bill_with_vat_capitalises_only_goods(org, supplier, mall):
    p = cs.start_project(Project.objects.create(organization=org, code="P6", name="Annex", property=mall.property, building=mall.building, budget=D("100000")))
    ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount="11500", input_vat="1500", project=p)
    assert cs.spent(p) == D("10000.00") and net(org, "1300") == D("10000") and net(org, "2200") == D("1500") and net(org, "2000", "credit") == D("11500")
    assert acc.trial_balance(org)["balanced"]


# ---------------- withholding tax ----------------
def test_payment_with_withholding_splits_cash_and_tax_payable(org, supplier):
    b = ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount="1150", input_vat="150")
    ps.pay_bill(b, "1150", "bank_transfer", ON, "FT-1", withholding="23")
    b.refresh_from_db()
    assert b.status == "paid" and b.balance == 0
    assert net(org, "2000", "credit") == 0 and net(org, "1010", "credit") == D("1127") and net(org, "2210", "credit") == D("23")
    assert ps.withholding_balance(org) == D("23.00")
    assert acc.trial_balance(org)["balanced"]


def test_withholding_validation_and_partial_payments(org, supplier):
    b = ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount="1000")
    for w in ("-1", "500"):
        with pytest.raises(DomainError):
            ps.pay_bill(b, "500", "cash", ON, withholding=w)
    ps.pay_bill(b, "500", "cash", ON, withholding="10")
    ps.pay_bill(b, "500", "bank_transfer", ON, "R2", withholding="10")
    assert ps.withholding_balance(org) == D("20.00") and net(org, "1000", "credit") == D("490")


def test_remit_withholding(org, supplier):
    b = ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount="1000")
    ps.pay_bill(b, "1000", "bank_transfer", ON, withholding="30")
    with pytest.raises(DomainError, match="owed"):
        ps.remit_withholding(org, "31", "bank_transfer", ON)
    r = ps.remit_withholding(org, "30", "bank_transfer", ON, "TAX-1")
    assert r.number.startswith("WHT") and ps.withholding_balance(org) == 0 and net(org, "1010", "credit") == D("1000")
    with pytest.raises(DomainError):
        ps.remit_withholding(org, "1", "bank_transfer", ON)
    t = ps.tax_summary(org, date(2026, 1, 1), date(2026, 12, 31))
    assert t["withheld"] == D("30") and t["remitted"] == D("30") and t["withholding_owed_now"] == 0


def test_tax_over_api_and_roles(api, org, supplier):
    r = post(api, "/api/v1/procurement/bills/", {"supplier": supplier.id, "amount": "1150", "input_vat": "150", "date": "2026-03-10", "due_date": "2026-03-31",
                                                 "expense_key": "utilities_expense"})
    assert r.status_code == 201 and D(str(r.data["input_vat"])) == D("150"), r.data
    p = post(api, f"/api/v1/procurement/bills/{r.data['id']}/pay/", {"amount": "1150", "withholding": "23", "date": "2026-03-11"})
    assert p.status_code == 201 and D(str(p.data["withholding"])) == D("23")
    w = post(api, "/api/v1/procurement/withholding/", {"amount": "23", "date": "2026-03-20", "reference": "TX1"})
    assert w.status_code == 201
    assert post(api, "/api/v1/procurement/withholding/", {"amount": "1"}).status_code == 400
    t = api.get("/api/v1/procurement/reports/tax/?start=2026-01-01&end=2026-12-31").data
    assert D(str(t["input_vat"])) == D("150") and D(str(t["remitted"])) == D("23")
    cashier = client_for(make_user(org, Role.CASHIER, "cash6"))
    assert post(cashier, "/api/v1/procurement/withholding/", {"amount": "1"}).status_code == 403


# ---------------- depreciation ----------------
def mk(org, **kw):
    base = dict(code="A1", name="Generator", cost="120000", life_months=12, in_service_date=date(2026, 1, 15), in_ledger=True)
    base.update(kw)
    return asv.register_asset(org, base.pop("code"), base.pop("name"), base.pop("cost"), base.pop("life_months"), base.pop("in_service_date"), **base)


def test_straight_line_runs_only_completed_months_and_is_idempotent(org):
    a = mk(org)
    r = asv.run_depreciation(org, date(2026, 3, 31))
    assert r["entries"] == 3 and r["total"] == D("30000.00")
    assert net(org, "5950") == D("30000") and net(org, "1410", "credit") == D("30000")
    a.refresh_from_db()
    assert a.accumulated == D("30000.00") and a.net_book_value == D("90000.00")
    assert asv.run_depreciation(org, date(2026, 3, 31))["entries"] == 0  # idempotent
    assert asv.run_depreciation(org, date(2026, 4, 15))["entries"] == 0  # April not finished
    assert asv.run_depreciation(org, date(2030, 1, 1))["entries"] == 9  # to the end of life only
    a.refresh_from_db()
    assert a.accumulated == D("120000.00") and a.net_book_value == 0
    assert asv.run_depreciation(org, date(2031, 1, 1))["entries"] == 0
    assert acc.trial_balance(org)["balanced"]


def test_last_month_absorbs_rounding(org):
    a = mk(org, code="R3", cost="1000", life_months=3, in_service_date=date(2026, 1, 1))
    asv.run_depreciation(org, date(2026, 3, 31))
    assert sorted(e.amount for e in a.entries.all()) == [D("333.33"), D("333.33"), D("333.34")]
    a.refresh_from_db()
    assert a.accumulated == D("1000.00")


def test_salvage_value_is_kept(org):
    a = mk(org, code="S1", cost="10000", salvage_value="1000", life_months=9, in_service_date=date(2026, 1, 1))
    asv.run_depreciation(org, date(2026, 12, 31))
    a.refresh_from_db()
    assert a.accumulated == D("9000.00") and a.net_book_value == D("1000.00")


def test_opening_asset_posts_cost_accumulated_and_equity(org):
    a = mk(org, code="O1", cost="100000", salvage_value="10000", life_months=60, in_service_date=date(2026, 1, 10), opening=True, depreciated_through=date(2026, 2, 20))
    a.refresh_from_db()
    assert a.accumulated == D("3000.00") and a.last_period_end == date(2026, 2, 28)  # Jan + Feb already depreciated (1,500 each)
    assert net(org, "1400") == D("100000") and net(org, "1410", "credit") == D("3000") and net(org, "3100", "credit") == D("97000")
    assert asv.run_depreciation(org, date(2026, 4, 30))["entries"] == 2  # March and April only
    a.refresh_from_db()
    assert a.accumulated == D("6000.00") and acc.trial_balance(org)["balanced"]


def test_asset_validation(org, mall):
    with pytest.raises(DomainError):
        mk(org, salvage_value="120000")
    with pytest.raises(DomainError):
        mk(org, life_months=0)
    mk(org)
    with pytest.raises(DomainError, match="already exists"):
        mk(org)
    p = Project.objects.create(organization=org, code="PX", name="x", property=mall.property, building=mall.building, budget=D("1000"))
    with pytest.raises(DomainError, match="capitalized"):
        mk(org, code="PA", project=p)


def test_asset_from_capitalized_project_limits_to_capitalized_cost(org, mall):
    p = cs.start_project(Project.objects.create(organization=org, code="PC", name="Floor 3", property=mall.property, building=mall.building, budget=D("100000")))
    cs.record_cost(p, ON, "Frame", 60000, settled_by="bank")
    cs.record_progress(p, ON, 100)
    cs.complete_project(p)
    cs.capitalize(p, ON)
    a = mk(org, code="PC1", cost="40000", project=p, in_service_date=date(2026, 4, 1), property=mall.property)
    assert a.project_id == p.id and net(org, "1400") == D("60000")  # nothing extra posted by registration
    with pytest.raises(DomainError, match="left to register"):
        mk(org, code="PC2", cost="30000", project=p)
    mk(org, code="PC3", cost="20000", project=p)


def test_assets_over_api(api, org, mall):
    r = post(api, "/api/v1/assets/create/", {"code": "G1", "name": "Generator", "cost": "120000", "life_months": 12, "in_service_date": "2026-01-01", "in_ledger": True,
                                               "property": mall.property.id})
    assert r.status_code == 201, r.data
    run = post(api, "/api/v1/assets/run/", {"as_of": "2026-02-28"})
    assert run.status_code == 201 and run.data["entries"] == 2
    assert len(api.get(f"/api/v1/assets/{r.data['id']}/entries/").data) == 2
    reg = api.get("/api/v1/assets/register/").data
    assert D(str(reg["total_accumulated"])) == D("20000") and D(str(reg["total_nbv"])) == D("100000")
    assert post(api, "/api/v1/assets/create/", {"code": "G1", "name": "dup", "cost": "1", "life_months": 1, "in_service_date": "2026-01-01", "in_ledger": True}).status_code == 400
    cashier = client_for(make_user(org, Role.CASHIER, "cash7"))
    assert post(cashier, "/api/v1/assets/run/", {}).status_code == 403
