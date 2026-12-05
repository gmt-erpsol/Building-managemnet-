"""Configurable posting engine.

Business modules never choose debit and credit accounts. They describe what happened (an *event* such as
"stock.issue", the *amounts* involved, and the *context*: building, floor, unit, warehouse, item group, project,
cost centre, purpose ...). This module finds the most specific active PostingRule for that context and date,
builds balanced journal lines from it, and stores a frozen trace of the rule on the journal entry.

Rules are database rows edited by finance users (with simulation, approval and history). The EVENTS table below
only names the events the application can raise and the amounts each carries; it contains no accounts.
"""
from datetime import date as Date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.models import Role, record_audit

from .models import (Account, AccountingError, AccountingSettings, AccountMapping, ConfigChange, PostingRule,
                     PostingRuleLine)
from .services import D, ZERO, create_journal

CONDITION_KEYS = ("building", "floor", "unit", "warehouse", "item_group", "project", "cost_center", "purpose", "tax_category", "cost_code", "category")
DIM_KEYS = ("property", "building", "floor", "cost_center")


def _r(label, passthrough=False, hint=""):
    return {"label": label, "passthrough": passthrough, "hint": hint}


# event -> module, label, roles (amounts the transaction carries), sample (for validation / simulation)
EVENTS = {
    "tenant.invoice": dict(module="billing", label="Tenant invoice (rent, service charge, utilities, penalties)",
        roles={"receivable": _r("Total billed"), "revenue": _r("Revenue (net)", True, "rental_income"), "tax": _r("Tax charged", True, "vat_payable")},
        sample={"receivable": "1150", "revenue": "1000", "tax": "150"}, required=["receivable"]),
    "payroll.approve": dict(module="hr", label="Payroll approved (salaries, income tax, pension)",
        roles={"salary": _r("Gross salaries and allowances"), "employer_pension": _r("Employer pension contribution"), "paye": _r("Employment income tax withheld"),
               "pension": _r("Pension payable (employee + employer, older combined account)"), "employee_pension": _r("Employee pension withheld from pay (payable)"),
               "employer_pension_payable": _r("Employer pension payable"), "deductions": _r("Other deductions withheld"), "net": _r("Net salaries payable")},
        sample={"salary": "10000", "employer_pension": "770", "paye": "1500", "pension": "1470", "employee_pension": "700", "employer_pension_payable": "770", "deductions": "200", "net": "7600"}, required=["salary", "net"]),
    "payroll.pay": dict(module="hr", label="Net salaries paid to employees",
        roles={"payable": _r("Net salaries paid"), "settlement": _r("Cash or bank paid", True, "bank")},
        sample={"payable": "7600", "settlement": "7600"}, required=["payable"]),
    "payroll.remit": dict(module="hr", label="Income tax and pension paid to the authorities",
        roles={"paye": _r("Employment income tax paid"), "pension": _r("Pension contributions paid (older combined account)"), "employee_pension": _r("Employee pension paid over"),
               "employer_pension_payable": _r("Employer pension paid over"), "settlement": _r("Cash or bank paid", True, "bank")},
        sample={"paye": "1500", "pension": "1470", "employee_pension": "700", "employer_pension_payable": "770", "settlement": "2970"}, required=["settlement"]),
    "tenant.credit_note": dict(module="billing", label="Tenant credit note",
        roles={"revenue": _r("Revenue reversed (net)", True, "rental_income"), "tax": _r("Tax reversed", True, "vat_payable"), "receivable": _r("Total credited")},
        sample={"receivable": "1150", "revenue": "1000", "tax": "150"}, required=["receivable"]),
    "tenant.payment": dict(module="billing", label="Tenant rent / invoice payment received",
        roles={"settlement": _r("Cash or bank received", True, "bank"), "withholding": _r("Tax withheld by tenant"), "receivable": _r("Total settled")},
        sample={"settlement": "900", "withholding": "100", "receivable": "1000"}, required=["receivable"]),
    "tenant.deposit.received": dict(module="billing", label="Security deposit received",
        roles={"settlement": _r("Cash or bank received", True, "bank"), "deposit": _r("Deposit held")},
        sample={"settlement": "5000", "deposit": "5000"}, required=["deposit"]),
    "tenant.deposit.settlement": dict(module="billing", label="Security deposit refunded / applied / retained",
        roles={"held": _r("Deposit released"), "refund": _r("Refunded to tenant"), "arrears": _r("Applied to arrears"), "deduction": _r("Kept as income")},
        sample={"held": "5000", "refund": "3000", "arrears": "1500", "deduction": "500"}, required=["held"]),
    "hotel.charge": dict(module="hotel", label="Hotel folio charge (room, food and beverage, other)",
        roles={"receivable": _r("Total charged"), "revenue": _r("Revenue (net)", True, "hotel_room_revenue"), "tax": _r("Tax charged", True, "vat_payable")},
        sample={"receivable": "1150", "revenue": "1000", "tax": "150"}, required=["receivable"]),
    "hotel.payment": dict(module="hotel", label="Hotel guest payment",
        roles={"settlement": _r("Cash or bank received", True, "bank"), "receivable": _r("Guest balance settled")},
        sample={"settlement": "1000", "receivable": "1000"}, required=["receivable"]),
    "hotel.deposit": dict(module="hotel", label="Guest deposit / advance payment",
        roles={"settlement": _r("Cash or bank received", True, "bank"), "deposit": _r("Deposit held")},
        sample={"settlement": "1000", "deposit": "1000"}, required=["deposit"]),
    "hotel.refund": dict(module="hotel", label="Guest deposit refund",
        roles={"deposit": _r("Deposit released"), "settlement": _r("Cash or bank paid", True, "bank")},
        sample={"settlement": "400", "deposit": "400"}, required=["deposit"]),
    "hotel.deposit.forfeit": dict(module="hotel", label="Guest deposit forfeited (cancellation / no-show)",
        roles={"deposit": _r("Deposit released"), "income": _r("Forfeited deposit income")},
        sample={"deposit": "400", "income": "400"}, required=["deposit"]),
    "hotel.deposit.apply": dict(module="hotel", label="Guest deposit applied to the folio",
        roles={"deposit": _r("Deposit used"), "receivable": _r("Folio settled")},
        sample={"deposit": "500", "receivable": "500"}, required=["deposit"]),
    "outlet.sale": dict(module="hotel", label="Cafe / restaurant / service outlet sale",
        roles={"settlement": _r("Cash or bank received", True, "cash"), "revenue": _r("Revenue (net)", True, "fnb_revenue"), "tax": _r("Tax charged", True, "vat_payable")},
        sample={"settlement": "1150", "revenue": "1000", "tax": "150"}, required=["settlement"]),
    "purchase.receipt": dict(module="procurement", label="Goods / services received against a purchase order",
        roles={"stock": _r("Stock items received"), "other": _r("Non-stock lines received", True, "maintenance_expense"), "total": _r("Total received (not yet invoiced)")},
        sample={"stock": "700", "other": "300", "total": "1000"}, required=["total"]),
    "supplier.payment": dict(module="procurement", label="Supplier payment",
        roles={"payable": _r("Bill settled"), "settlement": _r("Cash or bank paid", True, "bank"), "withholding": _r("Tax withheld from supplier")},
        sample={"payable": "1000", "settlement": "980", "withholding": "20"}, required=["payable"]),
    "supplier.wht.remit": dict(module="procurement", label="Withholding tax paid to the tax authority",
        roles={"withholding": _r("Tax remitted"), "settlement": _r("Cash or bank paid", True, "bank")},
        sample={"withholding": "100", "settlement": "100"}, required=["withholding"]),
    "tenant.advance.received": dict(module="billing", label="Advance rent received (prepaid by the tenant)",
        roles={"settlement": _r("Cash or bank received", True, "bank"), "advance": _r("Advance held")},
        sample={"settlement": "3000", "advance": "3000"}, required=["advance"]),
    "tenant.advance.apply": dict(module="billing", label="Advance rent applied to an invoice",
        roles={"advance": _r("Advance used"), "receivable": _r("Invoice settled")},
        sample={"advance": "1000", "receivable": "1000"}, required=["advance"]),
    "hotel.discount": dict(module="hotel", label="Guest discount / allowance",
        roles={"discount": _r("Discount (net)"), "tax": _r("Tax reversed", True, "vat_payable"), "receivable": _r("Folio reduced")},
        sample={"discount": "100", "tax": "15", "receivable": "115"}, required=["receivable"]),
    "supplier.bill": dict(module="procurement", label="Supplier invoice (bill)",
        roles={"expense": _r("Goods / expense (net)", True, "maintenance_expense"), "tax": _r("Input tax", True, "vat_payable"), "payable": _r("Total owed")},
        sample={"expense": "1000", "tax": "150", "payable": "1150"}, required=["payable"]),
    "supplier.advance": dict(module="procurement", label="Advance paid to a supplier",
        roles={"advance": _r("Advance paid"), "settlement": _r("Cash or bank paid", True, "bank")},
        sample={"advance": "500", "settlement": "500"}, required=["advance"]),
    "supplier.advance.apply": dict(module="procurement", label="Supplier advance applied to a bill",
        roles={"payable": _r("Bill settled"), "advance": _r("Advance used")},
        sample={"payable": "500", "advance": "500"}, required=["payable"]),
    "purchase.return": dict(module="procurement", label="Goods returned to the supplier",
        roles={"stock": _r("Stock returned"), "other": _r("Non-stock returned", True, "maintenance_expense"), "total": _r("Total returned")},
        sample={"stock": "200", "other": "0", "total": "200"}, required=["total"]),
    "asset.purchase": dict(module="assets", label="Fixed asset purchase",
        roles={"cost": _r("Asset cost"), "settlement": _r("Cash or bank paid", True, "bank"), "payable": _r("Owed to supplier")},
        sample={"cost": "1000", "settlement": "1000"}, required=["cost"]),
    "asset.opening": dict(module="assets", label="Opening fixed asset balance",
        roles={"cost": _r("Asset cost"), "accumulated": _r("Accumulated depreciation to date"), "equity": _r("Net opening balance")},
        sample={"cost": "1000", "accumulated": "300", "equity": "700"}, required=["cost"]),
    "asset.disposal": dict(module="assets", label="Fixed asset disposal",
        roles={"settlement": _r("Cash or bank received", True, "bank"), "accumulated": _r("Accumulated depreciation removed"), "loss": _r("Loss on disposal"),
               "cost": _r("Asset cost removed"), "gain": _r("Gain on disposal")},
        sample={"settlement": "500", "accumulated": "300", "loss": "200", "cost": "1000"}, required=["cost"]),
    "general.receipt": dict(module="general", label="Cash / bank receipt (not from a tenant or guest)",
        roles={"settlement": _r("Cash or bank received", True, "bank"), "income": _r("Credited account", True, "other_revenue"), "tax": _r("Tax", True, "vat_payable")},
        sample={"settlement": "1000", "income": "1000"}, required=["settlement"]),
    "general.payment": dict(module="general", label="Cash / bank payment",
        roles={"settlement": _r("Cash or bank paid", True, "bank"), "debit": _r("Debited account", True, "maintenance_expense"), "tax": _r("Input tax", True, "vat_payable")},
        sample={"settlement": "1000", "debit": "1000"}, required=["settlement"]),
    "general.expense": dict(module="general", label="Expense (paid or accrued)",
        roles={"expense": _r("Expense (net)", True, "maintenance_expense"), "tax": _r("Input tax", True, "vat_payable"), "settlement": _r("Cash, bank or payable", True, "bank")},
        sample={"expense": "1000", "tax": "150", "settlement": "1150"}, required=["expense"]),
    "general.transfer": dict(module="general", label="Internal transfer (cash / bank / between accounts)",
        roles={"to": _r("Account receiving", True, "bank"), "from": _r("Account giving", True, "cash")},
        sample={"to": "500", "from": "500"}, required=["to"]),
    "stock.cogs": dict(module="procurement", label="Stock sold or consumed in sales (cost of goods sold)",
        roles={"value": _r("Cost of goods")}, sample={"value": "100"}, required=["value"]),
    "stock.opening": dict(module="procurement", label="Opening stock balance",
        roles={"value": _r("Stock value")}, sample={"value": "1000"}, required=["value"]),
    "stock.issue": dict(module="procurement", label="Material issue / consumption",
        roles={"value": _r("Cost of materials issued", True, "maintenance_expense")}, sample={"value": "1000"}, required=["value"]),
    "stock.return": dict(module="procurement", label="Material return to store",
        roles={"value": _r("Cost of materials returned", True, "maintenance_expense")}, sample={"value": "300"}, required=["value"]),
    "stock.transfer.out": dict(module="procurement", label="Warehouse transfer: leaving the source warehouse",
        roles={"value": _r("Cost transferred")}, sample={"value": "1000"}, required=["value"]),
    "stock.transfer.in": dict(module="procurement", label="Warehouse transfer: arriving at the destination warehouse",
        roles={"value": _r("Cost transferred")}, sample={"value": "1000"}, required=["value"]),
    "stock.adjust.gain": dict(module="procurement", label="Stock count surplus / adjustment gain",
        roles={"value": _r("Value of surplus")}, sample={"value": "200"}, required=["value"]),
    "stock.adjust.loss": dict(module="procurement", label="Stock count shortage / adjustment loss",
        roles={"value": _r("Value of shortage")}, sample={"value": "200"}, required=["value"]),
    "stock.writeoff.damaged": dict(module="procurement", label="Damaged stock written off",
        roles={"value": _r("Value written off")}, sample={"value": "150"}, required=["value"]),
    "stock.writeoff.expired": dict(module="procurement", label="Expired stock written off",
        roles={"value": _r("Value written off")}, sample={"value": "150"}, required=["value"]),
    "stock.landed_cost": dict(module="procurement", label="Landed cost (freight, duty, handling) added to stock",
        roles={"value": _r("Landed cost capitalised"), "payable": _r("Amount owed to the provider")}, sample={"value": "100", "payable": "100"}, required=["value"]),
    "construction.cost": dict(module="construction", label="Construction project cost",
        roles={"cost": _r("Cost of the work"), "payable": _r("Owed to contractor / supplier"), "retention": _r("Retention held back"),
               "settlement": _r("Paid in cash or bank", True, "bank")},
        sample={"cost": "1000", "payable": "900", "retention": "100"}, required=["cost"]),
    "construction.payment": dict(module="construction", label="Payment of a contractor cost",
        roles={"payable": _r("Amount owed settled"), "settlement": _r("Cash or bank paid", True, "bank")}, sample={"payable": "900", "settlement": "900"}, required=["payable"]),
    "construction.retention.release": dict(module="construction", label="Retention released to a contractor",
        roles={"retention": _r("Retention released"), "settlement": _r("Cash or bank paid", True, "bank")}, sample={"retention": "100", "settlement": "100"}, required=["retention"]),
    "construction.capitalize": dict(module="construction", label="Capitalise completed project costs (CWIP to fixed assets)",
        roles={"amount": _r("Cost capitalised")}, sample={"amount": "1000"}, required=["amount"]),
    "asset.depreciation": dict(module="assets", label="Monthly depreciation",
        roles={"amount": _r("Depreciation charge")}, sample={"amount": "100"}, required=["amount"]),
    "maintenance.workorder": dict(module="maintenance", label="Maintenance work order cost",
        roles={"amount": _r("Labour and material cost")}, sample={"amount": "500"}, required=["amount"]),
}

# Installed defaults: (event, name, conditions, [(side, role, account_key)]). account_key "" = account supplied by the transaction.
# Keys refer to the company's own Default Accounts, so a company that remaps a key changes every rule using it.
DR, CR = "debit", "credit"
_DEFAULTS = [
    ("tenant.invoice", "Tenant invoice", {}, [(DR, "receivable", "tenant_receivable"), (CR, "revenue", ""), (CR, "tax", "")]),
    ("payroll.approve", "Payroll approved", {}, [(DR, "salary", "salary_expense"), (DR, "employer_pension", "pension_expense"), (CR, "paye", "paye_payable"),
                                                 (CR, "employee_pension", "pension_employee_payable"), (CR, "employer_pension_payable", "pension_employer_payable"),
                                                 (CR, "deductions", "accrued_expenses"), (CR, "net", "salaries_payable")]),
    ("payroll.pay", "Net salaries paid", {}, [(DR, "payable", "salaries_payable"), (CR, "settlement", "")]),
    ("payroll.remit", "Income tax and pension remitted", {}, [(DR, "paye", "paye_payable"), (DR, "employee_pension", "pension_employee_payable"), (DR, "employer_pension_payable", "pension_employer_payable"), (CR, "settlement", "")]),
    ("tenant.credit_note", "Tenant credit note", {}, [(DR, "revenue", ""), (DR, "tax", ""), (CR, "receivable", "tenant_receivable")]),
    ("tenant.payment", "Tenant payment", {}, [(DR, "settlement", ""), (DR, "withholding", "withholding_receivable"), (CR, "receivable", "tenant_receivable")]),
    ("tenant.deposit.received", "Security deposit received", {}, [(DR, "settlement", ""), (CR, "deposit", "tenant_deposits")]),
    ("tenant.deposit.settlement", "Security deposit settlement", {},
        [(DR, "held", "tenant_deposits"), (CR, "refund", "bank"), (CR, "arrears", "tenant_receivable"), (CR, "deduction", "other_revenue")]),
    ("hotel.charge", "Hotel folio charge", {}, [(DR, "receivable", "guest_receivable"), (CR, "revenue", ""), (CR, "tax", "")]),
    ("hotel.payment", "Hotel guest payment", {}, [(DR, "settlement", ""), (CR, "receivable", "guest_receivable")]),
    ("hotel.deposit", "Guest deposit received", {}, [(DR, "settlement", ""), (CR, "deposit", "guest_deposits")]),
    ("hotel.refund", "Guest deposit refund", {}, [(DR, "deposit", "guest_deposits"), (CR, "settlement", "")]),
    ("hotel.deposit.forfeit", "Guest deposit forfeited", {}, [(DR, "deposit", "guest_deposits"), (CR, "income", "other_revenue")]),
    ("hotel.deposit.apply", "Guest deposit applied", {}, [(DR, "deposit", "guest_deposits"), (CR, "receivable", "guest_receivable")]),
    ("outlet.sale", "Outlet sale", {}, [(DR, "settlement", ""), (CR, "revenue", ""), (CR, "tax", "")]),
    ("purchase.receipt", "Goods received", {}, [(DR, "stock", "inventory"), (DR, "other", ""), (CR, "total", "accrued_expenses")]),
    ("purchase.receipt", "Goods received for a construction project", {"purpose": "construction"},
        [(DR, "stock", "inventory"), (DR, "other", "construction_wip"), (CR, "total", "accrued_expenses")]),
    ("supplier.payment", "Supplier payment", {}, [(DR, "payable", "accounts_payable"), (CR, "settlement", ""), (CR, "withholding", "withholding_payable")]),
    ("supplier.wht.remit", "Withholding tax remittance", {}, [(DR, "withholding", "withholding_payable"), (CR, "settlement", "")]),
    ("tenant.advance.received", "Advance rent received", {}, [(DR, "settlement", ""), (CR, "advance", "tenant_advances")]),
    ("tenant.advance.apply", "Advance rent applied", {}, [(DR, "advance", "tenant_advances"), (CR, "receivable", "tenant_receivable")]),
    ("hotel.discount", "Hotel discount", {}, [(DR, "discount", "hotel_discounts"), (DR, "tax", ""), (CR, "receivable", "guest_receivable")]),
    ("supplier.bill", "Supplier invoice", {}, [(DR, "expense", ""), (DR, "tax", "vat_payable"), (CR, "payable", "accounts_payable")]),
    ("supplier.advance", "Supplier advance paid", {}, [(DR, "advance", "supplier_advances"), (CR, "settlement", "")]),
    ("supplier.advance.apply", "Supplier advance applied", {}, [(DR, "payable", "accounts_payable"), (CR, "advance", "supplier_advances")]),
    ("purchase.return", "Purchase return", {}, [(DR, "total", "accrued_expenses"), (CR, "stock", "inventory"), (CR, "other", "")]),
    ("asset.purchase", "Fixed asset purchase", {}, [(DR, "cost", "fixed_assets"), (CR, "settlement", ""), (CR, "payable", "accounts_payable")]),
    ("asset.opening", "Opening fixed asset", {}, [(DR, "cost", "fixed_assets"), (CR, "accumulated", "accumulated_depreciation"), (CR, "equity", "retained_earnings")]),
    ("asset.disposal", "Fixed asset disposal", {}, [(DR, "settlement", ""), (DR, "accumulated", "accumulated_depreciation"), (DR, "loss", "loss_on_disposal"),
                                                    (CR, "cost", "fixed_assets"), (CR, "gain", "gain_on_disposal")]),
    ("general.receipt", "General receipt", {}, [(DR, "settlement", ""), (CR, "income", ""), (CR, "tax", "vat_payable")]),
    ("general.payment", "General payment", {}, [(DR, "debit", ""), (DR, "tax", "vat_payable"), (CR, "settlement", "")]),
    ("general.expense", "General expense", {}, [(DR, "expense", ""), (DR, "tax", "vat_payable"), (CR, "settlement", "")]),
    ("general.transfer", "Internal transfer", {}, [(DR, "to", ""), (CR, "from", "")]),
    ("stock.cogs", "Cost of goods sold", {}, [(DR, "value", "cost_of_goods_sold"), (CR, "value", "inventory")]),
    ("stock.opening", "Opening stock", {}, [(DR, "value", "inventory"), (CR, "value", "retained_earnings")]),
    ("stock.issue", "Material issue", {}, [(DR, "value", ""), (CR, "value", "inventory")]),
    ("stock.issue", "Material issue to a construction project", {"purpose": "construction"}, [(DR, "value", "construction_wip"), (CR, "value", "inventory")]),
    ("stock.return", "Material return", {}, [(DR, "value", "inventory"), (CR, "value", "")]),
    ("stock.return", "Material return from a construction project", {"purpose": "construction"}, [(DR, "value", "inventory"), (CR, "value", "construction_wip")]),
    ("stock.transfer.out", "Transfer out (to in-transit)", {}, [(DR, "value", "inventory_in_transit"), (CR, "value", "inventory")]),
    ("stock.transfer.in", "Transfer in (from in-transit)", {}, [(DR, "value", "inventory"), (CR, "value", "inventory_in_transit")]),
    ("stock.adjust.gain", "Stock surplus", {}, [(DR, "value", "inventory"), (CR, "value", "stock_gain")]),
    ("stock.adjust.loss", "Stock shortage", {}, [(DR, "value", "stock_adjustment_loss"), (CR, "value", "inventory")]),
    ("stock.writeoff.damaged", "Damaged stock", {}, [(DR, "value", "stock_damaged_expense"), (CR, "value", "inventory")]),
    ("stock.writeoff.expired", "Expired stock", {}, [(DR, "value", "stock_expired_expense"), (CR, "value", "inventory")]),
    ("stock.landed_cost", "Landed cost", {}, [(DR, "value", "inventory"), (CR, "payable", "accounts_payable")]),
    ("construction.cost", "Construction cost: capital", {"purpose": "capital"},
        [(DR, "cost", "construction_wip"), (CR, "payable", "accounts_payable"), (CR, "retention", "retention_payable"), (CR, "settlement", "")]),
    ("construction.cost", "Construction cost: expensed", {"purpose": "expense"},
        [(DR, "cost", "construction_expense"), (CR, "payable", "accounts_payable"), (CR, "retention", "retention_payable"), (CR, "settlement", "")]),
    ("construction.payment", "Contractor payment", {}, [(DR, "payable", "accounts_payable"), (CR, "settlement", "")]),
    ("construction.retention.release", "Retention release", {}, [(DR, "retention", "retention_payable"), (CR, "settlement", "")]),
    ("construction.capitalize", "Capitalise project (CWIP to fixed assets)", {}, [(DR, "amount", "fixed_assets"), (CR, "amount", "construction_wip")]),
    ("asset.depreciation", "Depreciation", {}, [(DR, "amount", "depreciation_expense"), (CR, "amount", "accumulated_depreciation")]),
    ("maintenance.workorder", "Maintenance work order", {}, [(DR, "amount", "maintenance_expense"), (CR, "amount", "accrued_expenses")]),
]
for _e, _n, _c, _ls in _DEFAULTS:
    assert _e in EVENTS, _e


# ---- settings, history ---------------------------------------------------------------------------------

def get_settings(org) -> AccountingSettings:
    """The company's accounting policy. First access also installs the default posting rules."""
    s = AccountingSettings.objects.filter(organization=org).first()
    if s is None:
        s = AccountingSettings.objects.create(organization=org)
    done = set(s.seeded_events or [])
    if {e for e, *_ in _DEFAULTS} - done:
        from .seed import ensure_extra_accounts
        ensure_extra_accounts(org)
        seed_default_rules(org, s)
    if PENSION_SPLIT not in set(s.seeded_events or []):
        upgrade_pension_rules(org, s)
    return s


PENSION_SPLIT = "payroll.pension_split"


def upgrade_pension_rules(org, settings):
    """Companies set up before employee and employer pension had their own accounts: switch the UNTOUCHED default payroll rules to the two new
    accounts. Skipped while a payroll is approved but its tax and pension are not yet paid over (that payroll's liability sits in the old
    combined account and must be settled the old way). Rules the company changed itself are never touched."""
    done = set(settings.seeded_events or [])
    if PENSION_SPLIT in done:
        return
    from apps.hr.models import PayrollRun
    if PayrollRun.objects.filter(organization=org, remit_journal__isnull=True).exclude(status="draft").exists():
        return                                    # try again later, after that payroll has been remitted
    from .seed import ensure_extra_accounts
    ensure_extra_accounts(org)
    if AccountMapping.objects.filter(organization=org, key__in=["pension_employee_payable", "pension_employer_payable"]).count() < 2:
        return                                    # the account codes 2271 / 2272 are used for something else: the company maps them in Accounting → Accounts
    for event, side in (("payroll.approve", CR), ("payroll.remit", DR)):
        for r in PostingRule.objects.filter(organization=org, event=event, is_default=True, status="active"):
            lines = list(r.lines.all())
            old = next((l for l in lines if l.role == "pension" and l.account_key == "pension_payable"), None)
            if old is None or any(l.role == "employee_pension" for l in lines):
                continue
            old.role, old.account_key = "employee_pension", "pension_employee_payable"
            old.save(update_fields=["role", "account_key"])
            PostingRuleLine.objects.create(rule=r, side=side, role="employer_pension_payable", account_key="pension_employer_payable", order=old.order + 1)
            log_change(org, None, "posting_rule", r.name, "update", {"pension": "one combined account"}, {"pension": "employee and employer pension on their own accounts"})
    done.add(PENSION_SPLIT)
    settings.seeded_events = sorted(done)
    settings.save(update_fields=["seeded_events"])


def log_change(org, user, kind, target, action, before=None, after=None):
    return ConfigChange.objects.create(organization=org, user=user if getattr(user, "pk", None) else None, kind=kind, target=str(target)[:200],
                                       action=action, before=before or {}, after=after or {})


def _plain(v):
    return str(v) if isinstance(v, (Date, Decimal)) else v


def rule_snapshot(rule: PostingRule) -> dict:
    return {"id": rule.id, "event": rule.event, "name": rule.name, "version": rule.version, "status": rule.status, "priority": rule.priority,
            "conditions": rule.conditions, "effective_from": _plain(rule.effective_from), "effective_to": _plain(rule.effective_to),
            "lines": [{"side": l.side, "role": l.role, "account": l.account.code if l.account_id else "", "account_key": l.account_key}
                      for l in rule.lines.select_related("account")]}


@transaction.atomic
def seed_default_rules(org, settings=None):
    """Install the default rules for every event not yet seeded for this company. Safe to repeat."""
    settings = settings or AccountingSettings.objects.get_or_create(organization=org)[0]
    done = set(settings.seeded_events or [])
    by_event = {}
    for e, name, cond, lines in _DEFAULTS:
        by_event.setdefault(e, []).append((name, cond, lines))
    for event, rules in by_event.items():
        if event in done:
            continue
        for name, cond, lines in rules:
            r = PostingRule.objects.create(organization=org, event=event, name=name, conditions=cond, status="active", is_default=True,
                                           priority=10 if cond else 0)
            for i, (side, role, key) in enumerate(lines):
                PostingRuleLine.objects.create(rule=r, side=side, role=role, account_key=key, order=i)
        done.add(event)
        if event == "payroll.remit":
            done.add(PENSION_SPLIT)               # a brand-new company already gets the split rules
    settings.seeded_events = sorted(done)
    settings.save(update_fields=["seeded_events"])
    return settings


def unit_context(unit):
    """Context and ledger dimensions for a transaction tied to a unit (building and floor come from the unit)."""
    if unit is None:
        return {}, {}
    f = unit.floor
    b = f.building
    return {"unit": unit, "floor": f, "building": b}, {"property": b.property, "building": b, "floor": f}


def place_context(building=None, floor=None, property=None, cost_center=None):
    """Context and dimensions for a transaction tied to a place (hotel, outlet, store ...)."""
    ctx = {k: v for k, v in (("building", building), ("floor", floor), ("cost_center", cost_center)) if v is not None}
    dims = dict(ctx)
    if property is not None:
        dims["property"] = property
    return ctx, dims


# ---- resolution ----------------------------------------------------------------------------------------

def normalize_context(ctx) -> dict:
    out = {}
    for k, v in (ctx or {}).items():
        if v is None or v == "":
            continue
        out[k] = str(getattr(v, "pk", v))
    return out


def _matches(conditions, ctx):
    for k, v in (conditions or {}).items():
        if v in (None, ""):
            continue
        if str(v) != ctx.get(k):
            return False
    return True


def _active_on(qs, on):
    return qs.filter(Q(effective_from__isnull=True) | Q(effective_from__lte=on)).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=on))


def resolve_rule(org, event, on, ctx):
    """Most specific matching active rule; ties go to higher priority, then the newer rule."""
    if event not in EVENTS:
        raise AccountingError(f"Unknown accounting event '{event}'.")
    get_settings(org)
    nctx = normalize_context(ctx)
    best, best_key = None, None
    for r in _active_on(PostingRule.objects.filter(organization=org, event=event, status="active"), on).prefetch_related("lines__account"):
        if not _matches(r.conditions, nctx):
            continue
        key = (len([v for v in r.conditions.values() if v not in (None, "")]), r.priority, r.id)
        if best is None or key > best_key:
            best, best_key = r, key
    if best is None:
        raise AccountingError(f"No active posting rule for '{EVENTS[event]['label']}' ({event}) on {on}. "
                              "Add one under Accounting setup > Posting rules.")
    return best


# ---- building lines ------------------------------------------------------------------------------------

def method_account(org, method):
    """Account for a payment method. A company can map any method ('mobile_money', 'cheque', ...) to its own account under Default accounts
    with the key 'method_<name>'; otherwise cash goes to 'cash' and everything else to 'bank'."""
    if method != "cash":
        from .bankctx import current
        from .models import BankAccount
        want = current()
        if want:                                                       # the person picked one of the company's bank accounts on the form
            b = BankAccount.objects.filter(organization=org, pk=want, is_active=True).select_related("account").first()
            if b is None:
                raise AccountingError("Unknown or inactive bank account.")
            return b.account
    m = AccountMapping.objects.filter(organization=org, key=f"method_{method}").select_related("account").first()
    if m:
        return m.account
    if method != "cash":
        from .models import BankAccount
        d = BankAccount.objects.filter(organization=org, is_default=True, is_active=True).select_related("account").first()
        if d:                                                          # the company's default bank account
            return d.account
    return _acct(org, "cash" if method == "cash" else "bank")


def _acct(org, ref):
    if isinstance(ref, Account):
        return ref
    m = AccountMapping.objects.filter(organization=org, key=ref).select_related("account").first()
    if m:
        return m.account
    a = Account.objects.filter(organization=org, code=ref).first()
    if a is None:
        raise AccountingError(f"Unknown account or default-account key '{ref}'.")
    return a


def _components(components):
    if isinstance(components, dict):
        components = [{"role": k, "amount": v} for k, v in components.items()]
    out = []
    for c in components:
        amt = D(c.get("amount"))
        if amt < 0:
            raise AccountingError(f"Negative amount for '{c.get('role')}'.")
        if amt > 0:
            out.append({**c, "amount": amt})
    return out


def build_lines(org, rule: PostingRule, components, dims=None, memo=""):
    comps = _components(components)
    ev = EVENTS[rule.event]
    for c in comps:
        if c["role"] not in ev["roles"]:
            raise AccountingError(f"Event {rule.event} has no amount called '{c['role']}'.")
    if not any(c["role"] in ev["required"] for c in comps):
        raise AccountingError("Nothing to post: the transaction amount is zero.")
    lines = []
    for rl in rule.lines.all():
        for c in [c for c in comps if c["role"] == rl.role]:
            if rl.account_id:
                account = rl.account
            elif c.get("account") is not None and c.get("override"):
                account = _acct(org, c["account"])          # the transaction insists on this account (e.g. a deposit refunded from cash) over the rule's default key
            elif rl.account_key:
                account = _acct(org, rl.account_key)
            elif c.get("account") is not None:
                account = _acct(org, c["account"])
            else:
                raise AccountingError(f"Rule '{rule.name}': the line for '{rl.role}' has no account and the transaction supplied none.")
            lines.append({"account": account, "role": rl.role, "side": rl.side, "amount": c["amount"],
                          "description": c.get("description") or memo})
    debit = sum((l["amount"] for l in lines if l["side"] == DR), ZERO)
    credit = sum((l["amount"] for l in lines if l["side"] == CR), ZERO)
    if debit != credit:
        raise AccountingError(f"Rule '{rule.name}' does not balance for this transaction: debits {debit} != credits {credit}.")
    if debit <= 0:
        raise AccountingError("Nothing to post: the transaction amount is zero.")
    return lines


def _journal_lines(lines, dims):
    dims = dims or {}
    out = []
    for l in lines:
        row = {"account": l["account"], "description": l["description"], **{k: dims.get(k) for k in DIM_KEYS if dims.get(k) is not None}}
        row["debit" if l["side"] == DR else "credit"] = l["amount"]
        out.append(row)
    return out


def trace_of(rule, lines, ctx):
    return {"rule": rule_snapshot(rule), "context": normalize_context(ctx),
            "lines": [{"side": l["side"], "role": l["role"], "account": l["account"].code, "name": l["account"].name, "amount": str(l["amount"])} for l in lines]}


@transaction.atomic
def post_event(org, event, on, components, *, ctx=None, dims=None, memo="", user=None, source_type="", source_id="", idempotency_key=None, post=True):
    """The single entry point business modules use. Returns the journal entry."""
    ctx = dict(ctx or {})
    dims = dict(dims or {})
    for k in DIM_KEYS:  # model instances in the context double as ledger dimensions
        if k not in dims and k in ctx and hasattr(ctx[k], "pk"):
            dims[k] = ctx[k]
    rule = resolve_rule(org, event, on, ctx)
    lines = build_lines(org, rule, components, dims, memo)
    return create_journal(organization=org, date=on, lines=_journal_lines(lines, dims), memo=memo, user=user, source_type=source_type or event,
                          source_id=source_id, idempotency_key=idempotency_key, post=post, rule=rule, trace=trace_of(rule, lines, ctx))


# ---- simulation ----------------------------------------------------------------------------------------

def simulate(org, event, on, amounts, ctx=None, accounts=None, rule: PostingRule = None):
    """Preview the entries a transaction would produce. Writes nothing. `rule` previews a specific (e.g. draft) rule."""
    if event not in EVENTS:
        raise AccountingError(f"Unknown accounting event '{event}'.")
    ev = EVENTS[event]
    accounts = accounts or {}
    comps = []
    for role, amt in (amounts or {}).items():
        c = {"role": role, "amount": amt}
        spec = ev["roles"].get(role)
        if spec and spec["passthrough"]:
            c["account"] = accounts.get(role) or spec["hint"]
        comps.append(c)
    problems = []
    try:
        chosen = rule or resolve_rule(org, event, on, ctx)
        lines = build_lines(org, chosen, comps, None, "simulation")
    except AccountingError as e:
        return {"ok": False, "error": str(e), "rule": rule_snapshot(rule) if rule else None, "lines": [], "problems": problems}
    return {"ok": True, "rule": {"id": chosen.id, "name": chosen.name, "version": chosen.version, "status": chosen.status,
                                 "specificity": len([v for v in chosen.conditions.values() if v not in (None, "")]), "conditions": chosen.conditions},
            "lines": [{"side": l["side"], "role": l["role"], "code": l["account"].code, "account": l["account"].name, "amount": l["amount"]} for l in lines],
            "total_debit": sum((l["amount"] for l in lines if l["side"] == DR), ZERO), "total_credit": sum((l["amount"] for l in lines if l["side"] == CR), ZERO),
            "balanced": True, "problems": problems}


# ---- validation and conflicts ---------------------------------------------------------------------------

def validate_rule(rule: PostingRule):
    errors, warnings = [], []
    ev = EVENTS.get(rule.event)
    if ev is None:
        return [f"Unknown event '{rule.event}'."], []
    lines = list(rule.lines.select_related("account"))
    if not any(l.side == DR for l in lines) or not any(l.side == CR for l in lines):
        errors.append("A rule needs at least one debit line and one credit line.")
    for k in (rule.conditions or {}):
        if k not in CONDITION_KEYS:
            errors.append(f"Unknown condition '{k}'.")
    if rule.effective_from and rule.effective_to and rule.effective_to < rule.effective_from:
        errors.append("The end date is before the start date.")
    for l in lines:
        spec = ev["roles"].get(l.role)
        if spec is None:
            errors.append(f"'{l.role}' is not an amount of this event.")
            continue
        if l.account_id:
            if not l.account.is_active or not l.account.is_postable:
                errors.append(f"Account {l.account.code} is inactive or not postable.")
            if l.account.organization_id != rule.organization_id:
                errors.append("An account belongs to another company.")
        elif l.account_key:
            m = AccountMapping.objects.filter(organization=rule.organization, key=l.account_key).select_related("account").first()
            if m is None:
                errors.append(f"Default account '{l.account_key}' is not set up (missing account).")
            elif not m.account.is_active or not m.account.is_postable:
                errors.append(f"Default account '{l.account_key}' points to an inactive or non-postable account.")
        elif not spec["passthrough"]:
            errors.append(f"The '{spec['label']}' line needs an account.")
        else:
            warnings.append(f"The '{spec['label']}' line takes its account from the transaction.")
    amounts = {k: D(v) for k, v in ev["sample"].items()}
    dr = sum((amounts.get(l.role, ZERO) for l in lines if l.side == DR), ZERO)
    cr = sum((amounts.get(l.role, ZERO) for l in lines if l.side == CR), ZERO)
    if dr != cr:
        errors.append(f"The rule does not balance on the sample transaction (debits {dr}, credits {cr}).")
    return errors, warnings


def check_conflicts(rule: PostingRule):
    out = []
    others = PostingRule.objects.filter(organization=rule.organization, event=rule.event, status="active").exclude(pk=rule.pk)
    for o in others:
        if o.id == rule.supersedes:
            continue
        a_from, a_to = rule.effective_from or Date.min, rule.effective_to or Date.max
        b_from, b_to = o.effective_from or Date.min, o.effective_to or Date.max
        if a_from > b_to or b_from > a_to:
            continue
        same = {k: str(v) for k, v in (o.conditions or {}).items() if v not in (None, "")} == {k: str(v) for k, v in (rule.conditions or {}).items() if v not in (None, "")}
        if same and o.priority == rule.priority:
            out.append({"level": "error", "message": f"Conflicts with active rule '{o.name}' v{o.version}: same conditions, same priority, overlapping dates."})
        elif same:
            out.append({"level": "warning", "message": f"Overlaps '{o.name}' v{o.version} (same conditions); priority decides which applies."})
    return out


# ---- authoring and approval workflow --------------------------------------------------------------------

AUTHORS = (Role.COMPANY_ADMIN, Role.FINANCE_MANAGER, Role.ACCOUNTANT)
APPROVERS = (Role.COMPANY_ADMIN, Role.FINANCE_MANAGER)


def _need_role(user, roles, what):
    if not getattr(user, "is_superuser", False) and getattr(user, "role", None) not in roles:
        raise AccountingError(f"Your role cannot {what}.")


def _clean_conditions(org, conditions):
    out = {}
    for k, v in (conditions or {}).items():
        if v in (None, ""):
            continue
        if k not in CONDITION_KEYS:
            raise AccountingError(f"Unknown condition '{k}'.")
        out[k] = str(v)
    return out


def _set_lines(rule, lines):
    rule.lines.all().delete()
    for i, l in enumerate(lines):
        if l.get("side") not in (DR, CR):
            raise AccountingError("Each line must be a debit or a credit.")
        acct = None
        if l.get("account"):
            acct = Account.objects.filter(organization=rule.organization, pk=l["account"]).first()
            if acct is None:
                raise AccountingError("Unknown account on a rule line.")
        PostingRuleLine.objects.create(rule=rule, side=l["side"], role=l.get("role", ""), account=acct, account_key=(l.get("account_key") or "") if not acct else "", order=i)


@transaction.atomic
def create_rule(org, user, *, event, name, lines, conditions=None, priority=0, effective_from=None, effective_to=None, description=""):
    _need_role(user, AUTHORS, "create posting rules")
    if event not in EVENTS:
        raise AccountingError(f"Unknown event '{event}'.")
    if not (name or "").strip():
        raise AccountingError("Give the rule a name.")
    get_settings(org)
    r = PostingRule.objects.create(organization=org, event=event, name=name.strip(), description=description, conditions=_clean_conditions(org, conditions),
                                   priority=int(priority or 0), effective_from=effective_from, effective_to=effective_to, created_by=user if getattr(user, "pk", None) else None)
    _set_lines(r, lines)
    log_change(org, user, "posting_rule", f"{r.event}: {r.name}", "create", after=rule_snapshot(r))
    return r


_UNSET = object()


@transaction.atomic
def update_rule(rule, user, *, name=None, lines=None, conditions=None, priority=None, effective_from=_UNSET, effective_to=_UNSET, description=None):
    _need_role(user, AUTHORS, "change posting rules")
    rule = PostingRule.objects.select_for_update().get(pk=rule.pk)
    if rule.status not in ("draft", "rejected"):
        raise AccountingError("Active rules cannot be edited. Use 'New version' to prepare a change.")
    before = rule_snapshot(rule)
    if name is not None:
        rule.name = name.strip()
    if description is not None:
        rule.description = description
    if conditions is not None:
        rule.conditions = _clean_conditions(rule.organization, conditions)
    if priority is not None:
        rule.priority = int(priority)
    if effective_from is not _UNSET:                      # only change the dates when the request actually sent them
        rule.effective_from = effective_from
    if effective_to is not _UNSET:
        rule.effective_to = effective_to
    rule.status = "draft"
    rule.save()
    if lines is not None:
        _set_lines(rule, lines)
    log_change(rule.organization, user, "posting_rule", f"{rule.event}: {rule.name}", "update", before, rule_snapshot(rule))
    return rule


@transaction.atomic
def submit_rule(rule, user):
    _need_role(user, AUTHORS, "submit posting rules")
    rule = PostingRule.objects.select_for_update().get(pk=rule.pk)
    if rule.status not in ("draft", "rejected"):
        raise AccountingError("Only draft rules can be submitted.")
    errors, _ = validate_rule(rule)
    errors += [c["message"] for c in check_conflicts(rule) if c["level"] == "error"]
    if errors:
        raise AccountingError("The rule cannot be submitted: " + " ".join(errors))
    rule.status, rule.submitted_by = "pending", user if getattr(user, "pk", None) else None
    rule.save(update_fields=["status", "submitted_by"])
    log_change(rule.organization, user, "posting_rule", f"{rule.event}: {rule.name}", "submit", after=rule_snapshot(rule))
    return rule


@transaction.atomic
def approve_rule(rule, user):
    _need_role(user, APPROVERS, "approve posting rules")
    rule = PostingRule.objects.select_for_update().get(pk=rule.pk)
    if rule.status != "pending":
        raise AccountingError("Only rules waiting for approval can be approved.")
    s = get_settings(rule.organization)
    if s.require_rule_approval and user.pk in (rule.created_by_id, rule.submitted_by_id) and not user.is_superuser:
        raise AccountingError("A different person must approve this rule (separation of duties).")
    errors, _ = validate_rule(rule)
    errors += [c["message"] for c in check_conflicts(rule) if c["level"] == "error"]
    if errors:
        raise AccountingError("The rule cannot be approved: " + " ".join(errors))
    if rule.supersedes:
        old = PostingRule.objects.filter(pk=rule.supersedes, organization=rule.organization).first()
        if old is not None:
            if rule.effective_from is None:
                raise AccountingError("A new version needs a start date so older transactions keep the old rule.")
            cut = rule.effective_from - timedelta(days=1)
            if old.effective_to is None or old.effective_to > cut:
                PostingRule.objects.filter(pk=old.pk).update(effective_to=cut)
    rule.status, rule.approved_by, rule.approved_at = "active", user if getattr(user, "pk", None) else None, timezone.now()
    rule.save(update_fields=["status", "approved_by", "approved_at"])
    log_change(rule.organization, user, "posting_rule", f"{rule.event}: {rule.name}", "approve", after=rule_snapshot(rule))
    record_audit(user, "posting_rule.approve", rule)
    return rule


@transaction.atomic
def reject_rule(rule, user, reason=""):
    _need_role(user, APPROVERS, "reject posting rules")
    rule = PostingRule.objects.select_for_update().get(pk=rule.pk)
    if rule.status != "pending":
        raise AccountingError("Only rules waiting for approval can be rejected.")
    rule.status = "rejected"
    rule.save(update_fields=["status"])
    log_change(rule.organization, user, "posting_rule", f"{rule.event}: {rule.name}", "reject", after={"reason": reason})
    return rule


@transaction.atomic
def retire_rule(rule, user, on=None):
    _need_role(user, APPROVERS, "retire posting rules")
    rule = PostingRule.objects.select_for_update().get(pk=rule.pk)
    if rule.status != "active":
        raise AccountingError("Only active rules can be retired.")
    on = on or timezone.localdate()
    others = _active_on(PostingRule.objects.filter(organization=rule.organization, event=rule.event, status="active").exclude(pk=rule.pk), on)
    if not others.exists():
        raise AccountingError("This is the last active rule for the event; transactions could no longer be posted. Add its replacement first.")
    rule.status = "retired"
    rule.save(update_fields=["status"])
    log_change(rule.organization, user, "posting_rule", f"{rule.event}: {rule.name}", "retire", after=rule_snapshot(rule))
    return rule


@transaction.atomic
def new_version(rule, user, effective_from=None):
    """Copy a rule into a draft for editing. The old version keeps applying to transactions before the new start date."""
    _need_role(user, AUTHORS, "create posting rules")
    rule = PostingRule.objects.get(pk=rule.pk)
    n = PostingRule.objects.create(organization=rule.organization, event=rule.event, name=rule.name, description=rule.description, conditions=dict(rule.conditions),
                                   priority=rule.priority, effective_from=effective_from, effective_to=None, version=rule.version + 1,
                                   supersedes=rule.id if rule.status == "active" else rule.supersedes, created_by=user if getattr(user, "pk", None) else None)
    for l in rule.lines.all():
        PostingRuleLine.objects.create(rule=n, side=l.side, role=l.role, account=l.account, account_key=l.account_key, order=l.order)
    log_change(rule.organization, user, "posting_rule", f"{n.event}: {n.name}", "new_version", after=rule_snapshot(n))
    return n


@transaction.atomic
def delete_rule(rule, user):
    _need_role(user, AUTHORS, "delete posting rules")
    if rule.status not in ("draft", "rejected"):
        raise AccountingError("Only draft rules can be deleted; retire active rules instead.")
    log_change(rule.organization, user, "posting_rule", f"{rule.event}: {rule.name}", "delete", before=rule_snapshot(rule))
    rule.delete()


# ---- default accounts (mappings) ----------------------------------------------------------------------

@transaction.atomic
def set_mapping(org, key, account, user):
    _need_role(user, APPROVERS + (Role.ACCOUNTANT,), "change default accounts")
    if account.organization_id != org.id:
        raise AccountingError("Account belongs to another company.")
    if not account.is_active or not account.is_postable:
        raise AccountingError("Choose an active account that can be posted to.")
    m = AccountMapping.objects.filter(organization=org, key=key).select_related("account").first()
    before = {"key": key, "account": m.account.code} if m else {}
    if m:
        m.account = account
        m.save(update_fields=["account"])
    else:
        AccountMapping.objects.create(organization=org, key=key, account=account)
    log_change(org, user, "default_account", key, "update" if m else "create", before, {"key": key, "account": account.code})
    return key


def setup_status(org):
    """Checklist for the accounting setup wizard."""
    from .models import AccountingPeriod, FiscalYear
    s = get_settings(org)
    needed = sorted({k for _e, _n, _c, ls in _DEFAULTS for _s, _r, k in ls if k})
    mapped = set(AccountMapping.objects.filter(organization=org).values_list("key", flat=True))
    missing = [k for k in needed if k not in mapped]
    bad_rules = []
    for r in PostingRule.objects.filter(organization=org, status="active"):
        errs, _ = validate_rule(r)
        if errs:
            bad_rules.append({"id": r.id, "name": r.name, "errors": errs})
    from apps.construction.models import CostCode
    from .models import CostCenter, TaxRate
    return {"cost_centers": CostCenter.objects.filter(organization=org).count(), "tax_rates": TaxRate.objects.filter(organization=org).count(),
            "cost_codes": CostCode.objects.filter(organization=org).count(),
            "accounts": Account.objects.filter(organization=org).count(), "fiscal_years": FiscalYear.objects.filter(organization=org).count(),
            "open_periods": AccountingPeriod.objects.filter(organization=org, is_closed=False).count(),
            "missing_default_accounts": missing, "active_rules": PostingRule.objects.filter(organization=org, status="active").count(),
            "pending_rules": PostingRule.objects.filter(organization=org, status="pending").count(), "invalid_rules": bad_rules,
            "vat_mode": s.vat_mode, "vat_rate_set": TaxRate.objects.filter(organization=org, is_withholding=False).exists(),
            "settings": {"inventory_valuation": s.inventory_valuation, "require_rule_approval": s.require_rule_approval,
                         "require_capitalization_review": s.require_capitalization_review, "tin": s.tin, "setup_completed": s.setup_completed}}
