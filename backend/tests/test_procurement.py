from datetime import date
from decimal import Decimal

import pytest

from apps.accounting import services as acc
from apps.construction import services as cs
from apps.construction.models import Project
from apps.core.exceptions import DomainError
from apps.core.models import Role
from apps.procurement import services as ps
from apps.procurement.models import StockItem, Supplier
from conftest import make_user

D = Decimal
ON = date(2026, 3, 10)


def tb(org, code, side):
    row = next((r for r in acc.trial_balance(org)["rows"] if r["code"] == code), None)
    return row[side] if row else D("0")


def net_debit(org, code):
    row = next((r for r in acc.trial_balance(org)["rows"] if r["code"] == code), None)
    return row["debit"] - row["credit"] if row else D("0")


@pytest.fixture
def buyer(org):
    return make_user(org, Role.PROCUREMENT_OFFICER, "buyer")


@pytest.fixture
def boss(org):
    return make_user(org, Role.FINANCE_MANAGER, "fm")


@pytest.fixture
def supplier(org):
    return Supplier.objects.create(organization=org, name="Addis Hardware")


@pytest.fixture
def cement(org):
    return StockItem.objects.create(organization=org, code="CEM", name="Cement", uom="bag")


def mkpo(org, supplier, buyer, cement, **kw):
    return ps.create_po(org=org, supplier=supplier, date=ON, user=buyer, lines=[
        {"item": cement, "qty": 100, "unit_price": "12.5"}, {"description": "Delivery service", "qty": 1, "unit_price": 800}], **kw)


def approved(org, supplier, buyer, boss, cement, **kw):
    return ps.approve_po(mkpo(org, supplier, buyer, cement, **kw), boss)


def test_separation_of_duties_on_approval(org, supplier, buyer, boss, cement, admin):
    po = mkpo(org, supplier, buyer, cement)
    assert po.total == D("2050")
    with pytest.raises(DomainError, match="role"):
        ps.approve_po(po, buyer)  # buyer's role cannot approve at all
    fm_po = ps.create_po(org=org, supplier=supplier, date=ON, user=boss, lines=[{"description": "x", "qty": 1, "unit_price": 10}])
    with pytest.raises(DomainError, match="different person"):
        ps.approve_po(fm_po, boss)
    assert ps.approve_po(po, boss).status == "approved"
    own = ps.create_po(org=org, supplier=supplier, date=ON, user=admin, lines=[{"description": "x", "qty": 1, "unit_price": 10}])
    assert ps.approve_po(own, admin).status == "approved"  # company admin may approve own (small companies)


def test_receive_posts_inventory_and_accrual(org, supplier, buyer, boss, cement):
    po = approved(org, supplier, buyer, boss, cement)
    l_cem, l_srv = po.lines.order_by("id")
    ps.receive(po, [{"line": l_cem, "qty": 60}, {"line": l_srv, "qty": 1}], ON)
    cement.refresh_from_db()
    assert cement.qty_on_hand == D("60") and cement.stock_value == D("750.00")
    assert tb(org, "1200", "debit") == D("750.00") and tb(org, "5300", "debit") == D("800.00") and tb(org, "2300", "credit") == D("1550.00")
    po.refresh_from_db()
    assert po.status == "part_received"
    with pytest.raises(DomainError, match="outstanding"):
        ps.receive(po, [{"line": l_cem, "qty": 41}], ON)
    ps.receive(po, [{"line": l_cem, "qty": 40}], ON)
    po.refresh_from_db()
    assert po.status == "received" and acc.trial_balance(org)["balanced"]


def test_cannot_receive_unapproved_order(org, supplier, buyer, cement):
    po = mkpo(org, supplier, buyer, cement)
    with pytest.raises(DomainError, match="approved"):
        ps.receive(po, [{"line": po.lines.first(), "qty": 1}], ON)


def test_bill_cannot_exceed_goods_received_and_duplicates_are_blocked(org, supplier, buyer, boss, cement):
    po = approved(org, supplier, buyer, boss, cement)
    ps.receive(po, [{"line": po.lines.order_by("id").first(), "qty": 60}], ON)
    with pytest.raises(DomainError, match="received"):
        ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount=751, po=po, supplier_ref="S-1")
    bill = ps.create_bill(org=org, supplier=supplier, date=ON, due_date=date(2026, 4, 10), amount=750, po=po, supplier_ref="S-1")
    assert tb(org, "2000", "credit") == D("750.00") and tb(org, "2300", "debit") == tb(org, "2300", "credit")
    with pytest.raises(DomainError, match="already"):
        ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount=1, po=po, supplier_ref="S-1")
    assert bill.number.startswith("BILL-2026-")


def test_payment_rules_and_ledger(org, supplier):
    bill = ps.create_bill(org=org, supplier=supplier, date=ON, due_date=date(2026, 4, 10), amount=1000, expense_key="utilities_expense", supplier_ref="EEP-9")
    assert tb(org, "5000", "debit") == D("1000.00")
    with pytest.raises(DomainError, match="more than"):
        ps.pay_bill(bill, 1001, "cash", ON)
    ps.pay_bill(bill, 400, "cash", ON)
    ps.pay_bill(bill, 600, "bank_transfer", ON, reference="FT123")
    bill.refresh_from_db()
    assert bill.status == "paid" and tb(org, "1000", "credit") == D("400.00") and tb(org, "1010", "credit") == D("600.00")
    assert tb(org, "2000", "debit") == tb(org, "2000", "credit")
    b2 = ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount=50, supplier_ref="X2")
    with pytest.raises(DomainError, match="duplicate"):
        ps.pay_bill(b2, 10, "bank_transfer", ON, reference="FT123")


def test_issue_stock_uses_average_cost_and_matches_ledger(org, supplier, buyer, boss, cement):
    po = approved(org, supplier, buyer, boss, cement)
    ps.receive(po, [{"line": po.lines.order_by("id").first(), "qty": 60}], ON)
    ps.issue_stock(cement, 20, ON, "Repairs")
    cement.refresh_from_db()
    assert cement.qty_on_hand == D("40") and cement.stock_value == D("500.00")
    with pytest.raises(DomainError, match="in stock"):
        ps.issue_stock(cement, 41, ON)
    assert ps.stock_valuation(org)["total_value"] == net_debit(org, "1200")
    ps.issue_stock(cement, 40, ON, "Rest")
    cement.refresh_from_db()
    assert cement.qty_on_hand == 0 and cement.stock_value == 0 and net_debit(org, "1200") == 0


def test_project_orders_flow_into_project_cost(org, mall, supplier, buyer, boss, cement):
    p = Project.objects.create(organization=org, code="P9", name="Annex", property=mall.property, building=mall.building, budget=D("50000"))
    cs.start_project(p)
    po = approved(org, supplier, buyer, boss, cement, project=p)
    ps.receive(po, [{"line": po.lines.order_by("id").last(), "qty": 1}], ON)  # the non-stock service line
    assert tb(org, "1300", "debit") == D("800.00") and cs.spent(p) == D("800.00")
    ps.receive(po, [{"line": po.lines.order_by("id").first(), "qty": 100}], ON)  # stock goes to inventory, not WIP yet
    assert tb(org, "1200", "debit") == D("1250.00") and cs.spent(p) == D("800.00")
    ps.issue_stock(cement, 10, ON, "Annex slab", project=p)
    assert cs.spent(p) == D("925.00") and tb(org, "1300", "debit") == D("925.00")
    assert acc.trial_balance(org)["balanced"]


def test_direct_bill_to_project_books_wip(org, mall, supplier):
    p = Project.objects.create(organization=org, code="P8", name="Fit-out", property=mall.property, budget=D("5000"))
    cs.start_project(p)
    ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount=2000, project=p, supplier_ref="C-1")
    assert tb(org, "1300", "debit") == D("2000.00") and tb(org, "2000", "credit") == D("2000.00")


def test_payables_aging(org, supplier):
    ps.create_bill(org=org, supplier=supplier, date=date(2026, 1, 1), due_date=date(2026, 1, 31), amount=300, supplier_ref="A")
    ps.create_bill(org=org, supplier=supplier, date=date(2026, 3, 1), due_date=date(2026, 4, 1), amount=200, supplier_ref="B")
    ag = ps.payables_aging(org, date(2026, 3, 15))
    assert ag["totals"]["31_60"] == D("300.00") and ag["totals"]["current"] == D("200.00") and ag["totals"]["total"] == D("500.00")


def test_cancel_only_before_receipt(org, supplier, buyer, boss, cement):
    po = approved(org, supplier, buyer, boss, cement)
    ps.receive(po, [{"line": po.lines.order_by("id").first(), "qty": 1}], ON)
    with pytest.raises(DomainError):
        ps.cancel_po(po)


def test_issue_gets_griv_number_and_grn_listed(org, supplier, buyer, boss, cement, api):
    po = approved(org, supplier, buyer, boss, cement)
    ps.receive(po, [{"line": po.lines.order_by("id").first(), "qty": 60}], ON)
    ps.issue_stock(cement, 5, ON, "A")
    ps.issue_stock(cement, 5, ON, "B")
    from apps.procurement.models import StockMovement
    refs = list(StockMovement.objects.filter(organization=org, kind="issue").order_by("id").values_list("reference", flat=True))
    assert refs == [f"GRIV-{ON.year}-000001", f"GRIV-{ON.year}-000002"]
    r = api.get("/api/v1/procurement/grns/")
    rows = r.data["results"] if isinstance(r.data, dict) else r.data
    assert rows and rows[0]["number"].startswith("GRN-") and rows[0]["po_number"] == po.number
