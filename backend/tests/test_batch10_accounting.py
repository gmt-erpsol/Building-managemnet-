"""Configurable accounting: posting rules, inventory with warehouses, construction costing, and the ten end-to-end scenarios.
Every scenario shows: the source transaction, the rule that applied, debit and credit accounts and amounts, the general ledger result,
the project or stock impact, and the audit trail."""
from datetime import date
from decimal import Decimal

import pytest

from apps.accounting import rules
from apps.accounting import services as acc
from apps.accounting.models import (Account, AccountingError, AccountMapping, ConfigChange, JournalEntry, PostingRule)
from apps.assets import services as asv
from apps.assets.models import FixedAsset
from apps.billing import services as bill
from apps.construction import services as cs
from apps.construction.models import CostCode, Project
from apps.core.exceptions import DomainError
from apps.core.models import AuditLog, Role
from apps.hotel import services as hs
from apps.hotel.models import Guest, Hotel, Outlet
from apps.procurement import inventory as inv
from apps.procurement import services as ps
from apps.procurement.models import ItemGroup, StockItem, StockLevel, StockMovement, Supplier, Warehouse
from conftest import client_for, make_user

D = Decimal
ON = date(2026, 3, 10)


def net(org, code, side="debit"):
    r = next((x for x in acc.trial_balance(org)["rows"] if x["code"] == code), None)
    if not r:
        return D("0")
    return r["debit"] - r["credit"] if side == "debit" else r["credit"] - r["debit"]


def lines_of(je):
    """Journal lines as sorted (side, account code, amount)."""
    return sorted(("D" if l.debit else "C", l.account.code, l.debit or l.credit) for l in JournalEntry.objects.get(pk=je.pk).lines.select_related("account"))


def L(*rows):
    return sorted((s, c, D(str(a))) for s, c, a in rows)


def applied_rule(je):
    je = JournalEntry.objects.get(pk=je.pk)
    return je.posting_trace["rule"]["name"], je.rule_version


@pytest.fixture
def buyer(org):
    return make_user(org, Role.PROCUREMENT_OFFICER, "buyer10")


@pytest.fixture
def fm(org):
    return make_user(org, Role.FINANCE_MANAGER, "fm10")


@pytest.fixture
def supplier(org):
    return Supplier.objects.create(organization=org, name="Addis Hardware")


@pytest.fixture
def store(org, mall, buyer, fm, supplier):
    """100 bags of cement bought at 12.50 and received into the site store (building and floor linked)."""
    grp = ItemGroup.objects.create(organization=org, code="CONST", name="Construction materials")
    cement = StockItem.objects.create(organization=org, code="CEM", name="Cement", uom="bag", group=grp)
    w1 = Warehouse.objects.create(organization=org, code="W1", name="Site store", building=mall.building, floor=mall.floor)
    w2 = Warehouse.objects.create(organization=org, code="W2", name="Annex store")
    po = ps.create_po(org=org, supplier=supplier, date=ON, user=buyer, lines=[{"item": cement, "qty": 100, "unit_price": "12.5"}])
    ps.approve_po(po, fm)
    grn = ps.receive(po, [{"line": po.lines.first(), "qty": 100}], ON, user=buyer, warehouse=w1)
    cement.refresh_from_db()
    import types
    return types.SimpleNamespace(item=cement, w1=w1, w2=w2, po=po, grn=grn, group=grp)


@pytest.fixture
def project(org, mall):
    return cs.start_project(Project.objects.create(organization=org, code="P10", name="Third floor", property=mall.property, building=mall.building,
                                                   floor=mall.floor, budget=D("500000")))


# ---------------------------------------------------------------------------------------------------------------------
# 1. Receive construction materials into a warehouse
def test_1_receive_materials_into_a_warehouse(org, mall, store):
    je = store.grn.journal
    assert lines_of(je) == L(("D", "1200", "1250"), ("C", "2300", "1250"))                    # Dr inventory / Cr goods received not invoiced
    assert applied_rule(je) == ("Goods received", 1)
    assert JournalEntry.objects.get(pk=je.pk).posting_trace["lines"][0]["amount"] == "1250.00"
    lv = StockLevel.objects.get(item=store.item, warehouse=store.w1)
    assert (lv.qty, lv.value) == (D("100"), D("1250.00")) and (store.item.qty_on_hand, store.item.stock_value) == (D("100"), D("1250.00"))
    mv = StockMovement.objects.get(item=store.item, kind="receipt")
    assert mv.warehouse_id == store.w1.id and mv.journal_id == je.id
    assert all(l.building_id == mall.building.id and l.floor_id == mall.floor.id for l in je.lines.all())   # ledger dimensions from the warehouse
    assert net(org, "1200") == D("1250.00") and acc.trial_balance(org)["balanced"]
    assert AuditLog.objects.filter(organization=org, action="po.receive").exists()


# 2. Transfer between warehouses
def test_2_transfer_between_warehouses(org, store, buyer):
    r = inv.transfer_stock(store.item, 40, store.w1, store.w2, ON, "rebalance", user=buyer)
    assert r["value"] == D("500.00")                                                          # valued at the source average cost (12.50)
    assert lines_of(r["out_journal"]) == L(("D", "1250", "500"), ("C", "1200", "500"))
    assert lines_of(r["in_journal"]) == L(("D", "1200", "500"), ("C", "1250", "500"))
    assert applied_rule(r["out_journal"])[0] == "Transfer out (to in-transit)" and applied_rule(r["in_journal"])[0] == "Transfer in (from in-transit)"
    a, b = StockLevel.objects.get(item=store.item, warehouse=store.w1), StockLevel.objects.get(item=store.item, warehouse=store.w2)
    assert (a.qty, a.value, b.qty, b.value) == (D("60"), D("750.00"), D("40"), D("500.00"))
    store.item.refresh_from_db()
    assert (store.item.qty_on_hand, store.item.stock_value) == (D("100"), D("1250.00"))        # transfers never change the total
    assert net(org, "1250") == 0 and net(org, "1200") == D("1250.00")                          # clearing account nets to zero
    with pytest.raises(DomainError, match="in stock"):
        inv.transfer_stock(store.item, 100, store.w1, store.w2, ON, user=buyer)
    with pytest.raises(DomainError, match="different"):
        inv.transfer_stock(store.item, 1, store.w1, store.w1, ON, user=buyer)
    assert AuditLog.objects.filter(organization=org, action="stock.transfer").exists()


# 3. Issue materials to a construction project
def test_3_issue_materials_to_a_project(org, store, project, buyer):
    ps.issue_stock(store.item, 10, ON, "slab pour", project=project, user=buyer, warehouse=store.w1)
    mv = StockMovement.objects.get(item=store.item, kind="issue")
    assert lines_of(mv.journal) == L(("D", "1300", "125"), ("C", "1200", "125"))              # Dr CWIP / Cr inventory
    assert applied_rule(mv.journal)[0] == "Material issue to a construction project"
    cost = project.costs.get()
    assert cost.amount == D("125.00") and cost.category == "materials" and cost.capitalizable and cost.journal_id == mv.journal_id
    assert cs.summary(project)["spent"] == D("125.00")                                        # project cost impact
    assert StockLevel.objects.get(item=store.item, warehouse=store.w1).qty == D("90")         # stock impact
    assert net(org, "1300") == D("125.00") and net(org, "1200") == D("1125.00")
    assert AuditLog.objects.filter(organization=org, action="stock.issue").exists()


# 4. Issue materials to maintenance
def test_4_issue_materials_to_maintenance(org, store, buyer):
    ps.issue_stock(store.item, 5, ON, "pipe repair", expense_key="maintenance_expense", user=buyer, warehouse=store.w1)
    mv = StockMovement.objects.get(item=store.item, kind="issue")
    assert lines_of(mv.journal) == L(("D", "5300", "62.50"), ("C", "1200", "62.50"))          # Dr repairs & maintenance / Cr inventory
    assert applied_rule(mv.journal)[0] == "Material issue"
    assert net(org, "5300") == D("62.50") and net(org, "1300") == 0


def test_4b_a_project_specific_rule_changes_the_treatment_without_code(org, store, project, buyer, fm, admin):
    """The directive's tenant-improvement example: one project's issues are expensed instead of capitalised, by configuration only."""
    rule = rules.create_rule(org, admin, event="stock.issue", name="Tenant improvement project issues", priority=20, conditions={"project": project.id},
                             lines=[{"side": "debit", "role": "value", "account_key": "construction_expense"}, {"side": "credit", "role": "value", "account_key": "inventory"}])
    rules.submit_rule(rule, admin)
    rules.approve_rule(rule, fm)                                                              # a second person approves
    ps.issue_stock(store.item, 10, ON, "fit-out", project=project, user=buyer, warehouse=store.w1)
    mv = StockMovement.objects.get(item=store.item, kind="issue")
    assert lines_of(mv.journal) == L(("D", "5400", "125"), ("C", "1200", "125"))
    assert applied_rule(mv.journal)[0] == "Tenant improvement project issues"
    assert project.costs.get().capitalizable is False                                          # the cost flag follows the ledger treatment
    assert ConfigChange.objects.filter(organization=org, kind="posting_rule", action="approve").exists()


# 5. Tenant rent payment
def test_5_tenant_rent_payment(org, vat, tenant, active_lease, mall):
    inv_ = bill.generate_invoices(org, date(2026, 1, 5))[0]
    assert lines_of(inv_.journal) == L(("D", "1110", "12075"), ("C", "4000", "10000"), ("C", "4300", "500"), ("C", "2200", "1575"))
    assert applied_rule(inv_.journal)[0] == "Tenant invoice"
    p = bill.record_payment(org=org, tenant=tenant, lease=active_lease, amount=12075, method="bank_transfer", date=date(2026, 1, 10), withheld=300)
    assert lines_of(p.journal) == L(("D", "1010", "11775"), ("D", "1150", "300"), ("C", "1110", "12075"))   # bank + tax withheld by the tenant / receivable
    assert applied_rule(p.journal)[0] == "Tenant payment"
    inv_.refresh_from_db()
    assert inv_.status == "paid" and net(org, "1110") == 0
    assert all(l.building_id == mall.building.id for l in p.journal.lines.all())
    assert acc.trial_balance(org)["balanced"] and AuditLog.objects.filter(organization=org, action="payment.create").exists()


# 6. Security deposit received and refunded
def test_6_security_deposit_received_and_refunded(org, vat, tenant, active_lease):
    bill.generate_invoices(org, date(2026, 1, 5))
    revenue_before = acc.income_statement(org, date(2026, 1, 1), date(2026, 12, 31))["total_revenue"]   # the rent invoice is real revenue
    p = bill.record_payment(org=org, tenant=tenant, lease=active_lease, purpose="deposit", amount=30000, method="bank_transfer", date=date(2026, 1, 2))
    assert lines_of(p.journal) == L(("D", "1010", "30000"), ("C", "2100", "30000"))           # a liability, not income
    assert applied_rule(p.journal)[0] == "Security deposit received"
    assert acc.income_statement(org, date(2026, 1, 1), date(2026, 12, 31))["total_revenue"] == revenue_before   # the deposit adds no revenue
    bill.settle_deposit(active_lease, 25000, 3000, 2000, date(2026, 6, 1))
    je = JournalEntry.objects.get(organization=org, source_type="deposit_settlement")
    assert lines_of(je) == L(("D", "2100", "30000"), ("C", "1010", "25000"), ("C", "1110", "3000"), ("C", "4900", "2000"))
    assert applied_rule(je)[0] == "Security deposit settlement"
    assert net(org, "2100", "credit") == 0                                                    # liability cleared: refund + arrears + retained


# 7. Hotel guest invoice and payment (plus a service outlet)
def test_7_hotel_guest_invoice_and_payment_and_cafe_sale(org, hotel):
    floor = hotel.floor
    Hotel.objects.filter(pk=hotel.hotel.pk).update(building=floor.building, floor=floor)
    hotel.hotel.refresh_from_db()
    res = hs.create_reservation(hotel=hotel.hotel, guest=Guest.objects.create(organization=org, full_name="G One"), room_type=hotel.rt,
                                check_in=date(2026, 3, 10), check_out=date(2026, 3, 12), room=hotel.r1)
    res = hs.check_in(res, on=date(2026, 3, 10))
    ch = hs.add_charge(res, "room", "Night 1", 2000, date(2026, 3, 10))
    assert lines_of(ch.journal) == L(("D", "1120", "2300"), ("C", "4100", "2000"), ("C", "2200", "300"))     # folio charge with configured VAT
    assert applied_rule(ch.journal)[0] == "Hotel folio charge"
    pay = hs.take_payment(res, 2300, "cash", date(2026, 3, 10))
    assert lines_of(pay.journal) == L(("D", "1000", "2300"), ("C", "1120", "2300"))
    assert applied_rule(pay.journal)[0] == "Hotel guest payment"
    assert all(l.building_id == floor.building_id and l.floor_id == floor.id for l in ch.journal.lines.all())
    assert net(org, "1120") == 0
    cafe = Outlet.objects.create(organization=org, code="CAFE", name="Lobby cafe", kind="cafe", building=floor.building, floor=floor)
    sale = hs.record_outlet_sale(cafe, 1000, "cash", date(2026, 3, 10), "Breakfast")
    assert lines_of(sale.journal) == L(("D", "1000", "1150"), ("C", "4200", "1000"), ("C", "2200", "150"))
    assert applied_rule(sale.journal)[0] == "Outlet sale"
    assert all(l.floor_id == floor.id for l in sale.journal.lines.all())


# 8. Contractor invoice against a construction project
def test_8_contractor_invoice_against_a_project(org, mall, project, fm):
    code = CostCode.objects.create(organization=org, code="STR", name="Structure", category="contractor", capitalizable=True)
    c = cs.record_cost(project, ON, "Steel frame stage 1", 100000, retention_percent=10, supplier="Habesha Steel", user=fm, cost_code=code)
    assert c.category == "contractor" and c.capitalizable and c.cost_code_id == code.id        # defaults come from the cost code
    assert lines_of(c.journal) == L(("D", "1300", "100000"), ("C", "2000", "90000"), ("C", "2400", "10000"))   # CWIP / payable + retention
    assert applied_rule(c.journal)[0] == "Construction cost: capital"
    assert c.retention_held == D("10000.00") and cs.summary(project)["spent"] == D("100000.00")
    fee = cs.record_cost(project, ON, "Permit fee", 5000, category="permits", capitalizable=False, settled_by="bank", user=fm)
    assert lines_of(fee.journal) == L(("D", "5400", "5000"), ("C", "1010", "5000"))            # non-capital cost expensed, not CWIP
    assert applied_rule(fee.journal)[0] == "Construction cost: expensed"
    paid = cs.pay_cost(c, 90000, "bank_transfer", ON, user=fm)
    pj = JournalEntry.objects.get(organization=org, source_type="project_payment")
    assert lines_of(pj) == L(("D", "2000", "90000"), ("C", "1010", "90000")) and applied_rule(pj)[0] == "Contractor payment"
    cs.allocate_cost(c, [{"floor": mall.floor.id}], "direct", user=fm)
    cs.record_progress(project, ON, 40)
    rep = cs.costing_report(project)
    assert rep["original_budget"] == D("500000.00") and rep["actual"] == D("105000.00") and rep["committed_open"] == 0
    assert rep["forecast_final_cost"] == D("500000.00") and rep["budget_variance"] == D("0.00")   # default estimate to complete = budget left
    assert {r["name"] for r in rep["by_cost_code"]} == {"STR Structure", "(no cost code)"}
    assert rep["by_floor"][0]["amount"] == D("100000.00") and rep["unallocated"] == D("5000.00")
    cs.set_estimate_to_complete(project, 450000)
    assert cs.costing_report(project)["forecast_final_cost"] == D("555000.00") and cs.costing_report(project)["budget_variance"] == D("-55000.00")


def test_8b_cost_allocation_methods(org, mall, project, fm):
    c = cs.record_cost(project, ON, "Shared works", 1000, settled_by="bank", user=fm)
    cs.allocate_cost(c, [{"floor": mall.floor.id, "percent": 70}, {"building": mall.building.id, "percent": 30}], "percent")
    assert sorted(a.amount for a in c.allocations.all()) == [D("300.00"), D("700.00")]
    with pytest.raises(DomainError, match="100"):
        cs.allocate_cost(c, [{"floor": mall.floor.id, "percent": 70}], "percent")
    cs.allocate_cost(c, [{"unit": mall.unit.id}, {"unit": mall.unit2.id}], "area")          # areas 100 and 50
    assert sorted(a.amount for a in c.allocations.all()) == [D("333.33"), D("666.67")]
    assert sum(a.amount for a in c.allocations.all()) == D("1000.00")


# 9. Complete a project and move eligible CWIP to fixed assets
def test_9_complete_and_capitalize_to_fixed_assets(org, mall, project, fm):
    cs.record_cost(project, ON, "Frame", 100000, settled_by="bank", user=fm)
    cs.record_cost(project, ON, "Permit", 5000, capitalizable=False, settled_by="bank", user=fm)
    cs.record_progress(project, ON, 100)
    cs.complete_project(project)
    rules.get_settings(org)
    st = rules.get_settings(org)
    st.require_capitalization_review = True
    st.save()
    with pytest.raises(DomainError, match="review"):
        cs.capitalize(project, ON, fm)
    cs.review_capitalization(project, fm)
    p = cs.capitalize(project, ON, fm, allocations=[{"floor": mall.floor.id, "percent": 60, "life_months": 240, "in_service": date(2026, 4, 1)},
                                                      {"building": mall.building.id, "percent": 40, "life_months": 120, "in_service": date(2026, 4, 1)}])
    je = JournalEntry.objects.get(organization=org, source_type="capitalize")
    assert lines_of(je) == L(("D", "1400", "100000"), ("C", "1300", "100000"))                 # only the capital part moves
    assert applied_rule(je)[0] == "Capitalise project (CWIP to fixed assets)"
    assert p.capitalized_amount == D("100000.00") and net(org, "1300") == 0 and net(org, "5400") == D("5000.00")
    assets = list(FixedAsset.objects.filter(organization=org, project=project).order_by("cost"))
    assert [a.cost for a in assets] == [D("40000.00"), D("60000.00")]
    assert assets[1].floor_id == mall.floor.id and assets[0].building_id == mall.building.id   # allocated to floor and building
    run = asv.run_depreciation(org, date(2026, 4, 30), fm)
    dj = JournalEntry.objects.filter(organization=org, source_type="depreciation")
    assert dj.count() == 2 and all(applied_rule(j)[0] == "Depreciation" for j in dj)
    assert net(org, "5950") == D("250.00") + D("333.33")                                        # 60000/240 + 40000/120


# 10. Changing a mapping must not touch history
def test_10_changing_a_mapping_does_not_rewrite_posted_entries(org, vat, tenant, active_lease, admin, fm):
    p1 = bill.record_payment(org=org, tenant=tenant, lease=active_lease, amount=1000, method="bank_transfer", date=date(2026, 3, 1))
    before = lines_of(p1.journal)
    assert before == L(("D", "1010", "1000"), ("C", "1110", "1000"))
    other = Account.objects.create(organization=org, code="1015", name="Bank - second account", type="asset")
    rules.set_mapping(org, "bank", other, admin)
    ch = ConfigChange.objects.filter(organization=org, kind="default_account", target="bank").latest("id")
    assert ch.before == {"key": "bank", "account": "1010"} and ch.after == {"key": "bank", "account": "1015"}
    p2 = bill.record_payment(org=org, tenant=tenant, lease=active_lease, amount=500, method="bank_transfer", date=date(2026, 3, 2))
    assert lines_of(p2.journal) == L(("D", "1015", "500"), ("C", "1110", "500"))               # new transactions follow the new mapping
    assert lines_of(p1.journal) == before                                                      # history is untouched
    assert net(org, "1010") == D("1000.00") and net(org, "1015") == D("500.00")
    je = JournalEntry.objects.get(pk=p1.journal_id)
    with pytest.raises(AccountingError):
        je.memo = "edited"
        je.save()                                                                              # posted entries are immutable


def test_10b_rule_versions_apply_by_date_and_old_entries_keep_their_rule(org, tenant, active_lease, admin, fm):
    old = PostingRule.objects.get(organization=org, event="tenant.payment", is_default=True)
    p1 = bill.record_payment(org=org, tenant=tenant, lease=active_lease, amount=1000, method="bank_transfer", date=date(2026, 3, 1))
    new_ar = Account.objects.create(organization=org, code="1111", name="Tenant receivables - new ledger", type="asset")
    v2 = rules.new_version(old, admin, effective_from=date(2026, 6, 1))
    rules.update_rule(v2, admin, effective_from=date(2026, 6, 1), effective_to=None,
                      lines=[{"side": "debit", "role": "settlement"}, {"side": "debit", "role": "withholding", "account_key": "withholding_receivable"},
                             {"side": "credit", "role": "receivable", "account": new_ar.id}])
    rules.submit_rule(v2, admin)
    rules.approve_rule(v2, fm)
    old.refresh_from_db()
    assert old.effective_to == date(2026, 5, 31) and v2.version == 2
    p_before = bill.record_payment(org=org, tenant=tenant, lease=active_lease, amount=100, method="bank_transfer", date=date(2026, 5, 20))
    p_after = bill.record_payment(org=org, tenant=tenant, lease=active_lease, amount=200, method="bank_transfer", date=date(2026, 6, 15))
    assert applied_rule(p1.journal) == ("Tenant payment", 1) and applied_rule(p_before.journal) == ("Tenant payment", 1)
    assert applied_rule(p_after.journal) == ("Tenant payment", 2)
    assert lines_of(p_after.journal) == L(("D", "1010", "200"), ("C", "1111", "200"))
    assert lines_of(p1.journal) == L(("D", "1010", "1000"), ("C", "1110", "1000"))


# ---------------------------------------------------------------------------------------------------------------------
# Rules engine behaviour
def test_simulation_previews_without_posting(org):
    before = JournalEntry.objects.filter(organization=org).count()
    r = rules.simulate(org, "stock.issue", ON, {"value": "100"}, {"purpose": "construction"})
    assert r["ok"] and r["rule"]["name"] == "Material issue to a construction project" and r["balanced"]
    assert [(l["side"], l["code"], l["amount"]) for l in r["lines"]] == [("debit", "1300", D("100.00")), ("credit", "1200", D("100.00"))]
    r2 = rules.simulate(org, "stock.issue", ON, {"value": "100"}, {"purpose": "maintenance"}, accounts={"value": "maintenance_expense"})
    assert r2["lines"][0]["code"] == "5300"
    assert JournalEntry.objects.filter(organization=org).count() == before
    assert rules.simulate(org, "stock.issue", ON, {"value": "0"})["ok"] is False


def test_more_specific_rule_wins_then_priority(org, admin, fm, mall):
    base = dict(event="asset.depreciation", lines=[{"side": "debit", "role": "amount", "account_key": "maintenance_expense"}, {"side": "credit", "role": "amount", "account_key": "accumulated_depreciation"}])
    generic = rules.create_rule(org, admin, name="Block A depreciation", conditions={"building": mall.building.id}, priority=0, **base)
    rules.submit_rule(generic, admin); rules.approve_rule(generic, fm)
    r = rules.simulate(org, "asset.depreciation", ON, {"amount": 10}, {"building": mall.building.id})
    assert r["rule"]["name"] == "Block A depreciation" and r["lines"][0]["code"] == "5300"
    assert rules.simulate(org, "asset.depreciation", ON, {"amount": 10}, {"building": 99999})["rule"]["name"] == "Depreciation"   # other building: the default


def test_invalid_rules_are_refused(org, admin):
    bad = rules.create_rule(org, admin, event="purchase.receipt", name="Unbalanced",
                            lines=[{"side": "debit", "role": "stock", "account_key": "inventory"}, {"side": "credit", "role": "total", "account_key": "accrued_expenses"}])
    with pytest.raises(AccountingError, match="balance"):
        rules.submit_rule(bad, admin)
    missing = rules.create_rule(org, admin, event="stock.issue", name="Missing account",
                                lines=[{"side": "debit", "role": "value", "account_key": "no_such_key"}, {"side": "credit", "role": "value", "account_key": "inventory"}])
    with pytest.raises(AccountingError, match="not set up"):
        rules.submit_rule(missing, admin)
    one_sided = rules.create_rule(org, admin, event="stock.issue", name="One sided", lines=[{"side": "debit", "role": "value", "account_key": "inventory"}])
    with pytest.raises(AccountingError, match="debit line and one credit"):
        rules.submit_rule(one_sided, admin)
    with pytest.raises(AccountingError):
        rules.create_rule(org, admin, event="not.an.event", name="x", lines=[])


def test_conflicting_rules_are_blocked_and_separation_of_duties_holds(org, admin, fm):
    lines = [{"side": "debit", "role": "amount", "account_key": "depreciation_expense"}, {"side": "credit", "role": "amount", "account_key": "accumulated_depreciation"}]
    a = rules.create_rule(org, admin, event="asset.depreciation", name="A", conditions={"purpose": "x"}, lines=lines)
    rules.submit_rule(a, admin)
    with pytest.raises(AccountingError, match="different person"):
        rules.approve_rule(a, admin)                                                           # the author cannot approve their own rule
    rules.approve_rule(a, fm)
    b = rules.create_rule(org, admin, event="asset.depreciation", name="B", conditions={"purpose": "x"}, lines=lines)
    with pytest.raises(AccountingError, match="Conflicts"):
        rules.submit_rule(b, admin)                                                            # same conditions, same priority, overlapping dates
    cashier = make_user(org, Role.CASHIER, "cash10")
    with pytest.raises(AccountingError, match="role"):
        rules.create_rule(org, cashier, event="asset.depreciation", name="C", lines=lines)
    st = rules.get_settings(org)
    st.require_rule_approval = False
    st.save()
    c = rules.create_rule(org, admin, event="asset.depreciation", name="D", conditions={"purpose": "y"}, lines=lines)
    rules.submit_rule(c, admin)
    assert rules.approve_rule(c, admin).status == "active"                                      # allowed once the company turns approval off


def test_active_rules_are_not_editable_and_last_rule_cannot_be_retired(org, admin):
    r = PostingRule.objects.get(organization=org, event="stock.landed_cost", is_default=True)
    with pytest.raises(AccountingError, match="New version"):
        rules.update_rule(r, admin, name="renamed")
    with pytest.raises(AccountingError, match="last active rule"):
        rules.retire_rule(r, admin)


def test_missing_rule_is_a_clear_error(org):
    PostingRule.objects.filter(organization=org, event="stock.landed_cost").update(status="retired")
    with pytest.raises(AccountingError, match="No active posting rule"):
        rules.post_event(org, "stock.landed_cost", ON, [{"role": "value", "amount": 10}, {"role": "payable", "amount": 10}])


def test_two_companies_have_independent_accounting(org, org2, admin, fm):
    custom = Account.objects.create(organization=org, code="5951", name="Plant depreciation", type="expense")
    r = rules.create_rule(org, admin, event="asset.depreciation", name="Plant", priority=5,
                          lines=[{"side": "debit", "role": "amount", "account": custom.id}, {"side": "credit", "role": "amount", "account_key": "accumulated_depreciation"}])
    rules.submit_rule(r, admin); rules.approve_rule(r, fm)
    a = rules.post_event(org, "asset.depreciation", ON, [{"role": "amount", "amount": 100}])
    b = rules.post_event(org2, "asset.depreciation", ON, [{"role": "amount", "amount": 100}])
    assert lines_of(a) == L(("D", "5951", "100"), ("C", "1410", "100")) and lines_of(b) == L(("D", "5950", "100"), ("C", "1410", "100"))
    assert not PostingRule.objects.filter(organization=org2, name="Plant").exists()


def test_account_safety_rules(org, api):
    acct = Account.objects.get(organization=org, code="1010")
    r = api.patch(f"/api/v1/accounting/accounts/{acct.id}/", {"is_active": False}, format="json")
    assert r.status_code == 400                                                                # used by a default account and active rules
    bill_acct = Account.objects.get(organization=org, code="2000")
    bill.record_payment  # noqa: B018 (module imported for the other tests)
    rules.post_event(org, "supplier.payment", ON, [{"role": "payable", "amount": 10}, {"role": "settlement", "amount": 10, "account": "bank"}])
    t = api.patch(f"/api/v1/accounting/accounts/{bill_acct.id}/", {"type": "expense"}, format="json")
    assert t.status_code == 400 and "posted transactions" in str(t.data)


# ---------------------------------------------------------------------------------------------------------------------
# Inventory operations
def test_stock_count_adjustments_writeoffs_returns_and_landed_cost(org, store, project, buyer):
    inv.adjust_stock(store.item, store.w1, 95, ON, "count", user=buyer)                       # 5 bags short
    loss = StockMovement.objects.get(item=store.item, kind="loss")
    assert lines_of(loss.journal) == L(("D", "5310", "62.50"), ("C", "1200", "62.50")) and applied_rule(loss.journal)[0] == "Stock shortage"
    inv.adjust_stock(store.item, store.w1, 96, ON, "recount", user=buyer)                     # 1 surplus at the average cost
    gain = StockMovement.objects.get(item=store.item, kind="gain")
    assert lines_of(gain.journal) == L(("D", "1200", "12.50"), ("C", "5300", "12.50"))
    inv.write_off_stock(store.item, 2, "damaged", store.w1, ON, "rain damage", user=buyer)
    inv.write_off_stock(store.item, 3, "expired", store.w1, ON, "past shelf life", user=buyer)
    assert lines_of(StockMovement.objects.get(kind="damaged").journal) == L(("D", "5320", "25"), ("C", "1200", "25"))
    assert lines_of(StockMovement.objects.get(kind="expired").journal) == L(("D", "5330", "37.5"), ("C", "1200", "37.5"))
    ps.issue_stock(store.item, 10, ON, "slab", project=project, user=buyer, warehouse=store.w1)
    inv.return_stock(store.item, 4, store.w1, ON, "unused", project=project, user=buyer)
    ret = StockMovement.objects.get(kind="return")
    assert lines_of(ret.journal) == L(("D", "1200", "50"), ("C", "1300", "50"))               # CWIP credited, inventory restored
    assert cs.summary(project)["spent"] == D("75.00")                                          # project cost reduced by the return
    lc = inv.add_landed_cost(store.grn, 200, "Freight", ON, user=buyer)
    assert lines_of(lc.journal) == L(("D", "1200", "200"), ("C", "2000", "200"))
    store.item.refresh_from_db()
    levels = StockLevel.objects.filter(item=store.item)
    assert store.item.qty_on_hand == sum(l.qty for l in levels) and store.item.stock_value == sum(l.value for l in levels)   # totals = sum of levels
    assert net(org, "1200") == store.item.stock_value                                          # ledger equals the stock valuation
    assert acc.trial_balance(org)["balanced"]


def test_stock_recorded_before_warehouses_is_adopted_by_the_default_warehouse(org, buyer):
    item = StockItem.objects.create(organization=org, code="OLD", name="Old stock", uom="pcs", qty_on_hand=D("10"), stock_value=D("100"))
    ps.issue_stock(item, 4, ON, "use", user=buyer)
    item.refresh_from_db()
    lv = StockLevel.objects.get(item=item)
    assert lv.warehouse.is_default and (lv.qty, lv.value) == (D("6"), D("60.00")) and item.qty_on_hand == D("6")


# ---------------------------------------------------------------------------------------------------------------------
# API and hierarchy
def test_rules_api_workflow_and_history(org, api, fm):
    ev = api.get("/api/v1/accounting/rule-events/").data
    assert any(e["key"] == "stock.issue" for e in ev["events"])
    created = api.post("/api/v1/accounting/rules/", {"event": "stock.issue", "name": "Via API", "priority": 3, "conditions": {"purpose": "tenant_improvement"},
                                                     "lines": [{"side": "debit", "role": "value", "account_key": "construction_wip"}, {"side": "credit", "role": "value", "account_key": "inventory"}]}, format="json")
    assert created.status_code == 201 and created.data["status"] == "draft"
    rid = created.data["id"]
    sim = api.post(f"/api/v1/accounting/rules/{rid}/simulate/", {"amounts": {"value": 50}}, format="json").data
    assert sim["ok"] and sim["lines"][0]["code"] == "1300"
    assert api.get(f"/api/v1/accounting/rules/{rid}/check/").data["errors"] == []
    assert api.post(f"/api/v1/accounting/rules/{rid}/submit/").status_code == 200
    assert api.post(f"/api/v1/accounting/rules/{rid}/approve/").status_code == 400            # the author (admin) cannot approve it
    ok = client_for(fm).post(f"/api/v1/accounting/rules/{rid}/approve/")
    assert ok.status_code == 200 and ok.data["status"] == "active"
    hist = api.get("/api/v1/accounting/config-history/").data
    assert [h["action"] for h in hist if h["target"].startswith("stock.issue: Via API")][:3] == ["approve", "submit", "create"]
    sim2 = api.post("/api/v1/accounting/simulate/", {"event": "stock.issue", "amounts": {"value": 50}, "context": {"purpose": "tenant_improvement"}}, format="json").data
    assert sim2["rule"]["name"] == "Via API"
    st = api.get("/api/v1/accounting/setup-status/").data
    assert st["missing_default_accounts"] == [] and st["active_rules"] >= 34 and st["invalid_rules"] == []
    cashier = client_for(make_user(org, Role.CASHIER, "cash11"))
    assert cashier.post("/api/v1/accounting/rules/", {"event": "stock.issue", "name": "n", "lines": []}, format="json").status_code == 403


def test_rules_are_private_to_each_company(api, api2, org2):
    r = api.post("/api/v1/accounting/rules/", {"event": "stock.issue", "name": "Mine", "lines": [{"side": "debit", "role": "value", "account_key": "construction_wip"},
                                                                                              {"side": "credit", "role": "value", "account_key": "inventory"}]}, format="json")
    assert r.status_code == 201
    assert api2.get(f"/api/v1/accounting/rules/{r.data['id']}/").status_code == 404
    assert all(x["name"] != "Mine" for x in api2.get("/api/v1/accounting/rules/").data["results"])


def test_hierarchy_company_building_floor_unit_without_choosing_a_property(api, org):
    b = api.post("/api/v1/buildings/", {"code": "B1", "name": "Tower"}, format="json")
    assert b.status_code == 201, b.data
    f = api.post("/api/v1/floors/", {"building": b.data["id"], "level": 0, "name": "Ground"}, format="json")
    u = api.post("/api/v1/units/", {"floor": f.data["id"], "code": "S1", "area_sqm": "40"}, format="json")
    assert f.status_code == 201 and u.status_code == 201
    from apps.properties.models import Building
    assert Building.objects.get(pk=b.data["id"]).organization_id == org.id
    # a cafe and a project are tied to the building and floor
    o = api.post("/api/v1/hotel/outlets/", {"code": "C1", "name": "Cafe", "kind": "cafe", "building": b.data["id"], "floor": f.data["id"]}, format="json")
    assert o.status_code == 201, o.data
    p = api.post("/api/v1/construction/projects/", {"code": "X1", "name": "Fit-out", "budget": "1000", "building": b.data["id"], "floor": f.data["id"]}, format="json")
    assert p.status_code == 201, p.data
    assert api.get(f"/api/v1/dashboard/summary/?building={b.data['id']}").status_code == 200


def test_warehouse_and_stock_api(org, api, mall, buyer, fm, supplier):
    w = api.post("/api/v1/procurement/warehouses/", {"code": "WA", "name": "Block A store", "building": mall.building.id, "floor": mall.floor.id}, format="json")
    w2 = api.post("/api/v1/procurement/warehouses/", {"code": "WB", "name": "Block B store"}, format="json")
    assert w.status_code == 201 and w2.status_code == 201
    it = api.post("/api/v1/procurement/items/", {"code": "PIPE", "name": "Pipe", "uom": "m"}, format="json").data
    api.post(f"/api/v1/procurement/items/{it['id']}/stock-in/", {"qty": 50, "unit_cost": 20, "kind": "opening", "warehouse": w.data["id"]}, format="json")
    t = api.post(f"/api/v1/procurement/items/{it['id']}/transfer/", {"qty": 20, "from_warehouse": w.data["id"], "to_warehouse": w2.data["id"]}, format="json")
    assert t.status_code == 201 and D(str(t.data["value"])) == D("400.00")
    rows = api.get("/api/v1/procurement/reports/stock-by-warehouse/").data["rows"]
    assert sorted((r["warehouse"], r["qty"]) for r in rows) == [("Block A store", D("30.000")), ("Block B store", D("20.000"))] or sorted((r["warehouse"], D(str(r["qty"]))) for r in rows) == [("Block A store", D("30.000")), ("Block B store", D("20.000"))]
    a = api.post(f"/api/v1/procurement/items/{it['id']}/adjust/", {"counted_qty": 28, "warehouse": w.data["id"], "reason": "count"}, format="json")
    assert a.status_code == 201 and D(str(a.data["difference"])) == D("-2.000")
