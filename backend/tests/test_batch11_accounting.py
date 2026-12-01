"""Batch 11: remaining postings through the rules engine, FIFO, advances, returns, discounts, general entries, setup APIs."""
from datetime import date
from decimal import Decimal

import pytest

from apps.accounting import rules
from apps.accounting import services as acc
from apps.accounting.general import post_general
from apps.accounting.models import Account, AccountingError, AccountingPeriod, JournalEntry, PostingRule
from apps.assets import services as asv
from apps.billing import services as bill
from apps.core.exceptions import DomainError
from apps.core.models import Role
from apps.hotel import services as hs
from apps.hotel.models import Guest
from apps.procurement import inventory as inv
from apps.procurement import services as ps
from apps.procurement.models import ItemGroup, StockItem, StockLevel, Supplier, Warehouse
from conftest import client_for, make_user

D = Decimal
ON = date(2026, 3, 10)


def net(org, code):
    r = next((x for x in acc.trial_balance(org)["rows"] if x["code"] == code), None)
    return (r["debit"] - r["credit"]) if r else D("0")


def lines_of(je):
    return sorted(("D" if l.debit else "C", l.account.code, l.debit or l.credit) for l in JournalEntry.objects.get(pk=je.pk).lines.select_related("account"))


def L(*rows):
    return sorted((s, c, D(str(a))) for s, c, a in rows)


def rule_name(je):
    return JournalEntry.objects.get(pk=je.pk).posting_trace["rule"]["name"]


@pytest.fixture
def supplier(org):
    return Supplier.objects.create(organization=org, name="Addis Hardware")


@pytest.fixture
def buyer(org):
    return make_user(org, Role.PROCUREMENT_OFFICER, "buyer11")


@pytest.fixture
def fm(org):
    return make_user(org, Role.FINANCE_MANAGER, "fm11")


@pytest.fixture
def item(org):
    return StockItem.objects.create(organization=org, code="SND", name="Sand", uom="t")


# ---------------------------------------------------------------- FIFO
def test_fifo_issues_oldest_cost_first(org, item, buyer):
    st = rules.get_settings(org)
    st.inventory_valuation = "fifo"
    st.save()
    ps.stock_in(item, 10, 10, ON, user=buyer)
    ps.stock_in(item, 10, 20, ON, user=buyer)
    ps.issue_stock(item, 15, ON, "use", user=buyer)                                           # 10 x 10 + 5 x 20 = 200 (weighted average would give 225)
    from apps.procurement.models import StockMovement
    mv = StockMovement.objects.get(item=item, kind="issue")
    assert lines_of(mv.journal) == L(("D", "5300", "200"), ("C", "1200", "200"))
    lv = StockLevel.objects.get(item=item)
    item.refresh_from_db()
    assert (lv.qty, lv.value, item.stock_value) == (D("5"), D("100.00"), D("100.00"))
    assert net(org, "1200") == D("100.00")


def test_switching_to_fifo_keeps_existing_stock_and_orders_new_layers(org, item, buyer, api):
    ps.stock_in(item, 10, 10, ON, user=buyer)                                                  # weighted-average era
    assert api.patch("/api/v1/accounting/settings/", {"inventory_valuation": "fifo"}, format="json").status_code == 200
    ps.stock_in(item, 10, 30, ON, user=buyer)
    ps.issue_stock(item, 12, ON, "use", user=buyer)                                            # 10 x 10 + 2 x 30 = 160
    item.refresh_from_db()
    assert item.stock_value == D("240.00") and item.qty_on_hand == D("8")
    assert net(org, "1200") == D("240.00")


# ---------------------------------------------------------------- supplier bills through the engine
def test_supplier_bill_direct_with_input_vat(org, supplier, fm):
    b = ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount=1150, input_vat=150, supplier_ref="S-1", expense_key="maintenance_expense", user=fm)
    assert lines_of(b.journal) == L(("D", "5300", "1000"), ("D", "2200", "150"), ("C", "2000", "1150"))
    assert rule_name(b.journal) == "Supplier invoice"


def test_supplier_bill_against_order_clears_goods_received_not_invoiced(org, supplier, buyer, fm, item):
    po = ps.create_po(org=org, supplier=supplier, date=ON, user=buyer, lines=[{"item": item, "qty": 10, "unit_price": 100}])
    ps.approve_po(po, fm)
    ps.receive(po, [{"line": po.lines.first(), "qty": 10}], ON, user=buyer)
    b = ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount=1000, po=po, supplier_ref="S-2", user=fm)
    assert lines_of(b.journal) == L(("D", "2300", "1000"), ("C", "2000", "1000"))
    assert net(org, "2300") == 0


def test_a_company_can_route_supplier_bills_differently_by_configuration(org, supplier, admin, fm):
    utilities = Account.objects.get(organization=org, code="5000")
    r = rules.create_rule(org, admin, event="supplier.bill", name="Direct bills to utilities", priority=5, conditions={"purpose": "direct"},
                          lines=[{"side": "debit", "role": "expense", "account": utilities.id}, {"side": "debit", "role": "tax", "account_key": "vat_payable"},
                                 {"side": "credit", "role": "payable", "account_key": "accounts_payable"}])
    rules.submit_rule(r, admin)
    rules.approve_rule(r, fm)
    b = ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount=500, supplier_ref="S-3", user=fm)
    assert lines_of(b.journal) == L(("D", "5000", "500"), ("C", "2000", "500"))


# ---------------------------------------------------------------- supplier advances and purchase returns
def test_supplier_advance_paid_and_applied(org, supplier, fm):
    adv = ps.pay_advance(org, supplier, 500, "bank_transfer", ON, user=fm)
    assert lines_of(adv.journal) == L(("D", "1350", "500"), ("C", "1010", "500")) and rule_name(adv.journal) == "Supplier advance paid"
    b = ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount=800, supplier_ref="S-4", user=fm)
    ps.apply_advance(adv, b, 300, ON, user=fm)
    b.refresh_from_db(); adv.refresh_from_db()
    assert (b.balance, adv.balance) == (D("500.00"), D("200.00"))
    assert net(org, "1350") == D("200.00")
    with pytest.raises(DomainError):
        ps.apply_advance(adv, b, 300, ON, user=fm)                                              # more than the advance balance


def test_purchase_return_reverses_goods_received(org, supplier, buyer, fm, item):
    po = ps.create_po(org=org, supplier=supplier, date=ON, user=buyer, lines=[{"item": item, "qty": 100, "unit_price": 12.5}])
    ps.approve_po(po, fm)
    ps.receive(po, [{"line": po.lines.first(), "qty": 100}], ON, user=buyer)
    pr = ps.return_goods(po, [{"line": po.lines.first(), "qty": 10}], ON, "wrong grade", user=buyer)
    assert lines_of(pr.journal) == L(("D", "2300", "125"), ("C", "1200", "125")) and rule_name(pr.journal) == "Purchase return"
    item.refresh_from_db(); po.refresh_from_db()
    assert item.qty_on_hand == D("90") and po.received_value == D("1125.00")
    ps.create_bill(org=org, supplier=supplier, date=ON, due_date=ON, amount=1125, po=po, supplier_ref="S-5", user=fm)
    with pytest.raises(DomainError, match="billed"):
        ps.return_goods(po, [{"line": po.lines.first(), "qty": 5}], ON, user=buyer)


# ---------------------------------------------------------------- tenant: advance rent, charge-type rules, payment methods
def test_advance_rent_is_a_liability_until_invoiced(org, vat, tenant, active_lease):
    p = bill.record_payment(org=org, tenant=tenant, lease=active_lease, amount=3000, method="bank_transfer", date=date(2026, 1, 2), purpose="advance")
    assert lines_of(p.journal) == L(("D", "1010", "3000"), ("C", "2150", "3000")) and rule_name(p.journal) == "Advance rent received"
    inv_ = bill.generate_invoices(org, date(2026, 1, 5))[0]
    inv_.refresh_from_db()
    assert inv_.amount_paid == D("3000.00")
    applied = JournalEntry.objects.get(organization=org, source_type="advance_apply")
    assert lines_of(applied) == L(("D", "2150", "3000"), ("C", "1110", "3000")) and rule_name(applied) == "Advance rent applied"
    assert net(org, "2150") == 0


def test_penalty_invoices_can_have_their_own_rule(org, vat, tenant, active_lease, admin, fm):
    other = Account.objects.get(organization=org, code="4900")
    r = rules.create_rule(org, admin, event="tenant.invoice", name="Penalties to other income", priority=5, conditions={"purpose": "penalty_income"},
                          lines=[{"side": "debit", "role": "receivable", "account_key": "tenant_receivable"}, {"side": "credit", "role": "revenue", "account": other.id},
                                 {"side": "credit", "role": "tax", "account_key": "vat_payable"}])
    rules.submit_rule(r, admin)
    rules.approve_rule(r, fm)
    inv_ = bill.create_invoice(org=org, tenant=tenant, lease=active_lease, issue_date=ON, due_date=ON, vat=False,
                               lines=[{"description": "Late fee", "amount": 100, "account_key": "penalty_income"}])
    assert lines_of(inv_.journal) == L(("D", "1110", "100"), ("C", "4900", "100")) and rule_name(inv_.journal) == "Penalties to other income"
    rent = bill.create_invoice(org=org, tenant=tenant, lease=active_lease, issue_date=ON, due_date=ON, vat=False, lines=[{"description": "Rent", "amount": 100, "account_key": "rental_income"}])
    assert rule_name(rent.journal) == "Tenant invoice"


def test_each_payment_method_can_have_its_own_account(org, vat, tenant, active_lease, admin):
    wallet = Account.objects.create(organization=org, code="1020", name="Telebirr wallet", type="asset")
    rules.set_mapping(org, "method_telebirr", wallet, admin)
    p = bill.record_payment(org=org, tenant=tenant, lease=active_lease, amount=500, method="telebirr", date=ON)
    assert lines_of(p.journal) == L(("D", "1020", "500"), ("C", "1110", "500"))
    q = bill.record_payment(org=org, tenant=tenant, lease=active_lease, amount=500, method="pos", date=ON)
    assert lines_of(q.journal) == L(("D", "1010", "500"), ("C", "1110", "500"))               # no mapping: falls back to the bank


def test_tax_inclusive_setting_carves_tax_out_of_entered_prices(org, vat, tenant, active_lease, api):
    api.patch("/api/v1/accounting/settings/", {"prices_include_tax": True}, format="json")
    inv_ = bill.create_invoice(org=org, tenant=tenant, lease=active_lease, issue_date=ON, due_date=ON, lines=[{"description": "Rent", "amount": 1150, "account_key": "rental_income"}])
    assert lines_of(inv_.journal) == L(("D", "1110", "1150"), ("C", "4000", "1000"), ("C", "2200", "150"))


# ---------------------------------------------------------------- hotel discount, assets, general entries
def test_hotel_discount_reduces_the_folio_and_reverses_tax(org, hotel, fm):
    res = hs.create_reservation(hotel=hotel.hotel, guest=Guest.objects.create(organization=org, full_name="G Two"), room_type=hotel.rt,
                                check_in=date(2026, 3, 10), check_out=date(2026, 3, 12), room=hotel.r1)
    res = hs.check_in(res, on=date(2026, 3, 10))
    hs.add_charge(res, "room", "Night 1", 2000, date(2026, 3, 10))
    d = hs.give_discount(res, 500, "loyalty", date(2026, 3, 10), user=fm)
    assert lines_of(d.journal) == L(("D", "4190", "500"), ("D", "2200", "75"), ("C", "1120", "575")) and rule_name(d.journal) == "Hotel discount"
    assert hs.folio(res)["balance_due"] == D("1725.00")
    with pytest.raises(DomainError, match="reason"):
        hs.give_discount(res, 100, " ", date(2026, 3, 10))
    with pytest.raises(DomainError, match="balance"):
        hs.give_discount(res, 5000, "too much", date(2026, 3, 10))


def test_fixed_asset_purchase_opening_and_disposal_follow_rules(org, fm):
    a = asv.register_asset(org, "PC1", "Server", 10000, 60, date(2026, 1, 1), purchase_method="bank_transfer", user=fm)
    je = JournalEntry.objects.get(organization=org, source_type="asset_purchase")
    assert lines_of(je) == L(("D", "1400", "10000"), ("C", "1010", "10000")) and rule_name(je) == "Fixed asset purchase"
    asv.register_asset(org, "OLD1", "Old truck", 6000, 60, date(2024, 1, 1), opening=True, depreciated_through=date(2025, 12, 31), user=fm)
    op = JournalEntry.objects.get(organization=org, source_type="asset_opening")
    assert rule_name(op) == "Opening fixed asset" and sum(l.debit for l in op.lines.all()) == sum(l.credit for l in op.lines.all())
    asv.dispose_asset(a, date(2026, 7, 15), proceeds=7000, method="bank_transfer", user=fm)
    dj = JournalEntry.objects.get(organization=org, source_type="asset_disposal")
    assert rule_name(dj) == "Fixed asset disposal" and acc.trial_balance(org)["balanced"]
    assert net(org, "1400") == D("6000.00")                                                    # only the opening asset is left


def test_general_cash_entries_post_through_rules(org, vat, fm):
    rent = Account.objects.get(organization=org, code="4900")
    je = post_general(org, "receipt", ON, 1150, method="cash", account=rent.id, vat=True, inclusive=True, memo="Hall hire", user=fm)
    assert lines_of(je) == L(("D", "1000", "1150"), ("C", "4900", "1000"), ("C", "2200", "150")) and rule_name(je) == "General receipt"
    cleaning = Account.objects.get(organization=org, code="5200")
    ex = post_general(org, "expense", ON, 200, method="bank_transfer", account=cleaning.id, memo="Cleaning", user=fm)
    assert lines_of(ex) == L(("D", "5200", "200"), ("C", "1010", "200"))
    tr = post_general(org, "transfer", ON, 300, from_account="1000", to_account="1010", memo="Bank deposit", user=fm)
    assert lines_of(tr) == L(("D", "1010", "300"), ("C", "1000", "300")) and rule_name(tr) == "Internal transfer"
    with pytest.raises(DomainError):
        post_general(org, "transfer", ON, 1, from_account="1000", to_account="1000")


def test_general_entries_api_and_roles(org, api):
    rent = Account.objects.get(organization=org, code="4900")
    r = api.post("/api/v1/accounting/transactions/", {"kind": "receipt", "amount": 100, "account": rent.id, "method": "cash", "memo": "Misc", "date": "2026-03-10"}, format="json")
    assert r.status_code == 201 and r.data["rule"] == "General receipt"
    guest = client_for(make_user(org, Role.STOREKEEPER, "store11"))
    assert guest.post("/api/v1/accounting/transactions/", {"kind": "receipt", "amount": 1, "account": rent.id}, format="json").status_code == 403


# ---------------------------------------------------------------- setup screens' APIs and safety
def test_fiscal_year_with_periods_and_period_lock(org, api, fm):
    r = api.post("/api/v1/accounting/fiscal-years/", {"name": "FY2030", "start_date": "2030-01-01", "end_date": "2030-12-31", "generate_periods": True}, format="json")
    assert r.status_code == 201 and AccountingPeriod.objects.filter(organization=org, fiscal_year_id=r.data["id"]).count() == 12
    p = AccountingPeriod.objects.get(organization=org, fiscal_year__name="FY2026", start_date=date(2026, 3, 1))
    assert client_for(fm).patch(f"/api/v1/accounting/periods/{p.id}/", {"is_closed": True}, format="json").status_code == 200
    rent = Account.objects.get(organization=org, code="4900")
    with pytest.raises(AccountingError):
        post_general(org, "receipt", ON, 10, account=rent.id)                                   # the March period is locked
    post_general(org, "receipt", date(2026, 4, 10), 10, account=rent.id)                       # April is still open


def test_chart_cost_centre_tax_and_cost_code_apis(org, api):
    top = api.post("/api/v1/accounting/accounts/", {"code": "6000", "name": "Operating costs", "type": "expense", "is_postable": False, "group": "Operating"}, format="json")
    sub = api.post("/api/v1/accounting/accounts/", {"code": "6010", "name": "Generator fuel", "type": "expense", "parent": top.data["id"], "report_class": "Operating"}, format="json")
    assert top.status_code == 201 and sub.status_code == 201 and sub.data["parent"] == top.data["id"]
    assert api.post("/api/v1/accounting/cost-centers/", {"code": "ENG", "name": "Engineering"}, format="json").status_code == 201
    t = api.post("/api/v1/accounting/tax-rates/", {"code": "TOT", "name": "Turnover tax", "rate_percent": "2", "effective_from": "2026-01-01", "category": "turnover", "is_inclusive": True}, format="json")
    assert t.status_code == 201
    c = api.post("/api/v1/construction/cost-codes/", {"code": "STR", "name": "Structure", "category": "contractor", "capitalizable": True}, format="json")
    assert c.status_code == 201
    st = api.get("/api/v1/accounting/setup-status/").data
    assert st["cost_centers"] == 1 and st["tax_rates"] >= 1 and st["cost_codes"] == 1
    cashier = client_for(make_user(org, Role.CASHIER, "cash12"))
    assert cashier.post("/api/v1/accounting/accounts/", {"code": "6999", "name": "x", "type": "expense"}, format="json").status_code == 403


def test_stock_issue_for_sale_posts_cost_of_goods_sold(org, api, item, buyer):
    ps.stock_in(item, 10, 10, ON, user=buyer)
    r = api.post(f"/api/v1/procurement/items/{item.id}/issue/", {"qty": 4, "purpose": "sale", "reason": "cafe sale", "date": "2026-03-10"}, format="json")
    assert r.status_code == 200
    from apps.procurement.models import StockMovement
    mv = StockMovement.objects.get(item=item, kind="issue")
    assert lines_of(mv.journal) == L(("D", "5710", "40"), ("C", "1200", "40")) and rule_name(mv.journal) == "Cost of goods sold"


def test_every_default_rule_validates_and_every_event_has_a_default(org):
    st = rules.setup_status(org)
    assert st["missing_default_accounts"] == [] and st["invalid_rules"] == []
    events_with_rule = set(PostingRule.objects.filter(organization=org, status="active").values_list("event", flat=True))
    assert events_with_rule == set(rules.EVENTS)


def test_advances_api(org, api, supplier):
    a = api.post("/api/v1/procurement/advances/", {"supplier": supplier.id, "amount": 250, "method": "bank_transfer", "date": "2026-03-10"}, format="json")
    assert a.status_code == 201 and D(str(a.data["balance"])) == D("250.00")
    bill_ = api.post("/api/v1/procurement/bills/", {"supplier": supplier.id, "amount": 400, "date": "2026-03-10", "due_date": "2026-03-31", "supplier_ref": "API-1"}, format="json")
    assert bill_.status_code == 201
    ap = api.post(f"/api/v1/procurement/advances/{a.data['id']}/apply/", {"bill": bill_.data["id"], "amount": 250, "date": "2026-03-10"}, format="json")
    assert ap.status_code == 200 and D(str(ap.data["balance"])) == 0
