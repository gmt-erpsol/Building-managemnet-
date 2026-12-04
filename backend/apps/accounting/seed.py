import calendar
from datetime import date, timedelta

from .models import Account, AccountingPeriod, AccountMapping, AccountType, FiscalYear

A, L, E, R, X = (AccountType.ASSET, AccountType.LIABILITY, AccountType.EQUITY, AccountType.REVENUE,
                 AccountType.EXPENSE)

# (code, name, type, mapping_key or None)
DEFAULT_CHART = [
    ("1000", "Cash on hand", A, "cash"),
    ("1010", "Bank", A, "bank"),
    ("1100", "Accounts receivable", A, "accounts_receivable"),
    ("1110", "Tenant receivables", A, "tenant_receivable"),
    ("1120", "Hotel guest receivables", A, "guest_receivable"),
    ("1130", "Security deposit receivables", A, "deposit_receivable"),
    ("1150", "Withholding tax receivable (prepaid tax)", A, "withholding_receivable"),
    ("1200", "Inventory", A, "inventory"),
    ("1250", "Inventory in transit (warehouse clearing)", A, "inventory_in_transit"),
    ("1300", "Construction work in progress", A, "construction_wip"),
    ("1350", "Supplier advances (prepayments)", A, "supplier_advances"),
    ("1400", "Property and equipment", A, "fixed_assets"),
    ("1410", "Accumulated depreciation", A, "accumulated_depreciation"),
    ("2000", "Accounts payable", L, "accounts_payable"),
    ("2100", "Tenant security deposits", L, "tenant_deposits"),
    ("2110", "Guest deposits", L, "guest_deposits"),
    ("2150", "Tenant advance rent received", L, "tenant_advances"),
    ("2200", "VAT payable", L, "vat_payable"),
    ("2210", "Withholding tax payable", L, "withholding_payable"),
    ("2250", "Salaries payable", L, "salaries_payable"),
    ("2260", "Employment income tax (PAYE) payable", L, "paye_payable"),
    ("2270", "Pension contributions payable", L, "pension_payable"),
    ("2271", "Employee pension payable (withheld from staff pay)", L, "pension_employee_payable"),
    ("2272", "Employer pension payable (company contribution)", L, "pension_employer_payable"),
    ("2300", "Accrued expenses", L, "accrued_expenses"),
    ("2400", "Construction retention payable", L, "retention_payable"),
    ("2500", "Loans payable", L, "loans_payable"),
    ("3000", "Owner capital", E, "owner_capital"),
    ("3100", "Retained earnings", E, "retained_earnings"),
    ("4000", "Rental income", R, "rental_income"),
    ("4100", "Hotel accommodation revenue", R, "hotel_room_revenue"),
    ("4190", "Hotel discounts allowed", R, "hotel_discounts"),
    ("4200", "Food and beverage revenue", R, "fnb_revenue"),
    ("4300", "Service charge income", R, "service_charge_income"),
    ("4400", "Utility recovery income", R, "utility_income"),
    ("4500", "Parking income", R, "parking_income"),
    ("4600", "Advertising income", R, "advertising_income"),
    ("4700", "Penalty income", R, "penalty_income"),
    ("4900", "Other operating revenue", R, "other_revenue"),
    ("4950", "Gain on disposal of assets", R, "gain_on_disposal"),
    ("4960", "Inventory gain (stock count surplus)", R, "stock_gain"),
    ("5000", "Utilities expense", X, "utilities_expense"),
    ("5100", "Security expense", X, None),
    ("5200", "Cleaning expense", X, None),
    ("5300", "Maintenance expense", X, "maintenance_expense"),
    ("5310", "Stock adjustment loss", X, "stock_adjustment_loss"),
    ("5320", "Damaged stock expense", X, "stock_damaged_expense"),
    ("5330", "Expired stock expense", X, "stock_expired_expense"),
    ("5400", "Construction expense (non-capital)", X, "construction_expense"),
    ("5500", "Hotel operating expenses", X, None),
    ("5600", "Employee expenses", X, None),
    ("5650", "Salaries and wages", X, "salary_expense"),
    ("5660", "Employer pension contribution", X, "pension_expense"),
    ("5700", "Food and beverage costs", X, None),
    ("5710", "Cost of goods sold", X, "cost_of_goods_sold"),
    ("5800", "Administrative expenses", X, None),
    ("5900", "Insurance", X, None),
    ("5950", "Depreciation", X, "depreciation_expense"),
    ("5960", "Loss on disposal of assets", X, "loss_on_disposal"),
]

# accounts introduced after the first release; added to existing default charts when their code is free
_LATE = {"stock_gain", "withholding_receivable", "inventory_in_transit", "gain_on_disposal", "stock_adjustment_loss", "stock_damaged_expense",
         "stock_expired_expense", "loss_on_disposal", "supplier_advances", "tenant_advances", "hotel_discounts", "cost_of_goods_sold",
         "salaries_payable", "paye_payable", "pension_payable", "salary_expense", "pension_expense", "pension_employee_payable", "pension_employer_payable"}


def ensure_extra_accounts(org):
    """Add the accounts introduced after the first release to a company whose chart predates them.
    Never overwrites: a code already used for something else is left alone and shown in the setup checklist."""
    for code, name, typ, key in DEFAULT_CHART:
        if key not in _LATE or AccountMapping.objects.filter(organization=org, key=key).exists():
            continue
        acct = Account.objects.filter(organization=org, code=code).first()
        if acct is None:
            acct = Account.objects.create(organization=org, code=code, name=name, type=typ)
            AccountMapping.objects.create(organization=org, key=key, account=acct)


def seed_default_chart(org):
    for code, name, typ, key in DEFAULT_CHART:
        acct = Account.objects.create(organization=org, code=code, name=name, type=typ)
        if key:
            AccountMapping.objects.create(organization=org, key=key, account=acct)
    from .rules import get_settings
    get_settings(org)  # installs the default posting rules for the new company
    from apps.assets.defaults import ensure_defaults_once
    ensure_defaults_once(org)  # standard depreciation classes (editable in Depreciation setup)


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    m += 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def create_fiscal_year(org, start: date, name: str) -> FiscalYear:
    """12 monthly periods beginning at `start` (configurable: Gregorian or Ethiopian-aligned start)."""
    end = _add_months(start, 12) - timedelta(days=1)
    fy = FiscalYear.objects.create(organization=org, name=name, start_date=start, end_date=end)
    for i in range(12):
        s = _add_months(start, i)
        e = _add_months(start, i + 1) - timedelta(days=1)
        AccountingPeriod.objects.create(organization=org, fiscal_year=fy, name=f"{name}-P{i + 1:02d}",
                                        start_date=s, end_date=e)
    return fy


def seed_default_chart_and_rules(org):
    seed_default_chart(org)
    from .rules import get_settings
    get_settings(org)  # installs the default posting rules
