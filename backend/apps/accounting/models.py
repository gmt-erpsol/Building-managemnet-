from decimal import Decimal

from django.db import models

from apps.core.exceptions import DomainError
from apps.core.models import OrgScopedModel, User


class AccountingError(DomainError):
    pass


class AccountType(models.TextChoices):
    ASSET = "asset", "Asset"
    LIABILITY = "liability", "Liability"
    EQUITY = "equity", "Equity"
    REVENUE = "revenue", "Revenue"
    EXPENSE = "expense", "Expense"


DEBIT_NORMAL = {AccountType.ASSET, AccountType.EXPENSE}


class Account(OrgScopedModel):
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=200)
    type = models.CharField(max_length=10, choices=AccountType.choices)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    is_postable = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    group = models.CharField(max_length=60, blank=True, help_text="Account group, e.g. Current assets")
    report_class = models.CharField(max_length=60, blank=True, help_text="Financial reporting classification")

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_account_code")]

    def __str__(self):
        return f"{self.code} {self.name}"


class FiscalYear(OrgScopedModel):
    name = models.CharField(max_length=50)
    start_date = models.DateField()
    end_date = models.DateField()
    is_closed = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="uniq_fy_name")]


class AccountingPeriod(OrgScopedModel):
    fiscal_year = models.ForeignKey(FiscalYear, on_delete=models.PROTECT, related_name="periods")
    name = models.CharField(max_length=50)
    start_date = models.DateField()
    end_date = models.DateField()
    is_closed = models.BooleanField(default=False)

    class Meta:
        ordering = ["start_date"]
        constraints = [models.UniqueConstraint(fields=["fiscal_year", "name"], name="uniq_period_name")]
        indexes = [models.Index(fields=["organization", "start_date", "end_date"])]


class CostCenter(OrgScopedModel):
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=200)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_costcenter_code")]


class AccountMapping(OrgScopedModel):
    """Configurable posting accounts, e.g. key 'tenant_receivable' -> account 1200.
    Operational modules post through these keys, never through hard-coded accounts."""
    key = models.CharField(max_length=60)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="uniq_mapping_key")]


class TaxRate(OrgScopedModel):
    """Configurable tax rates with effective dates. No rate is hard-coded anywhere."""
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=100)
    rate_percent = models.DecimalField(max_digits=7, decimal_places=4)
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    payable_account = models.ForeignKey(Account, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    is_withholding = models.BooleanField(default=False)
    category = models.CharField(max_length=40, blank=True, help_text="Tax category, e.g. standard, exempt, zero_rated")
    is_inclusive = models.BooleanField(default=False, help_text="Prices entered include this tax")
    threshold = models.DecimalField(max_digits=16, decimal_places=2, default=0, help_text="Withholding only: applies when the base (excluding VAT) is at least this amount")
    reporting_class = models.CharField(max_length=60, blank=True, help_text="Statutory report line this tax feeds")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code", "effective_from"],
                                               name="uniq_taxrate_version")]

    def __str__(self):
        return f"{self.code} {self.rate_percent}% from {self.effective_from}"


class JournalEntry(OrgScopedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        POSTED = "posted", "Posted"
        REVERSED = "reversed", "Reversed"

    number = models.CharField(max_length=30, null=True, blank=True)
    date = models.DateField()
    memo = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    source_type = models.CharField(max_length=40, blank=True)
    source_id = models.CharField(max_length=40, blank=True)
    idempotency_key = models.CharField(max_length=100, null=True, blank=True)
    rule_id = models.PositiveIntegerField(null=True, blank=True, help_text="Posting rule that produced this entry")
    rule_version = models.PositiveIntegerField(null=True, blank=True)
    posting_trace = models.JSONField(default=dict, blank=True, help_text="Frozen record of the rule, context and accounts used")
    reversal_of = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT,
                                       related_name="reversed_by")
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    posted_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    posted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="uniq_journal_number"),
            models.UniqueConstraint(fields=["organization", "idempotency_key"], name="uniq_journal_idem"),
        ]
        indexes = [models.Index(fields=["organization", "date", "status"])]

    def _db_status(self):
        return JournalEntry.objects.filter(pk=self.pk).values_list("status", flat=True).first() if self.pk else None

    def save(self, *a, **k):
        if self._db_status() in (self.Status.POSTED, self.Status.REVERSED):
            raise AccountingError("Posted journal entries are immutable; use a reversal.")
        super().save(*a, **k)

    def delete(self, *a, **k):
        if self.status != self.Status.DRAFT or self._db_status() != self.Status.DRAFT:
            raise AccountingError("Posted journal entries cannot be deleted.")
        super().delete(*a, **k)


class JournalLine(models.Model):
    entry = models.ForeignKey(JournalEntry, on_delete=models.CASCADE, related_name="lines")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="+")
    debit = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0"))
    credit = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0"))
    description = models.CharField(max_length=300, blank=True)
    cost_center = models.ForeignKey(CostCenter, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    property = models.ForeignKey("properties.Property", null=True, blank=True, on_delete=models.PROTECT,
                                 related_name="+")
    building = models.ForeignKey("properties.Building", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    floor = models.ForeignKey("properties.Floor", null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(debit__gte=0) & models.Q(credit__gte=0),
                                   name="line_non_negative"),
            models.CheckConstraint(
                condition=(models.Q(debit=0) & models.Q(credit__gt=0)) | (models.Q(credit=0) & models.Q(debit__gt=0)),
                name="line_one_side"),
        ]
        indexes = [models.Index(fields=["account"])]

    def _entry_status(self):
        return JournalEntry.objects.filter(pk=self.entry_id).values_list("status", flat=True).first()

    def save(self, *a, **k):
        if self._entry_status() != JournalEntry.Status.DRAFT:
            raise AccountingError("Lines of a posted journal are immutable.")
        super().save(*a, **k)

    def delete(self, *a, **k):
        if self._entry_status() != JournalEntry.Status.DRAFT:
            raise AccountingError("Lines of a posted journal are immutable.")
        super().delete(*a, **k)


# ---- configurable posting engine (rules are data, edited in the application) --------------------------

class AccountingSettings(OrgScopedModel):
    """Per-company accounting policy. One row per company."""
    class Valuation(models.TextChoices):
        WEIGHTED_AVERAGE = "weighted_average", "Weighted average"
        FIFO = "fifo", "FIFO (first in, first out)"

    inventory_valuation = models.CharField(max_length=20, choices=Valuation.choices, default=Valuation.WEIGHTED_AVERAGE)
    require_rule_approval = models.BooleanField(default=True, help_text="A second authorised person must approve posting-rule changes")
    require_capitalization_review = models.BooleanField(default=False, help_text="A project must be reviewed before its costs are capitalised")
    default_asset_life_months = models.PositiveIntegerField(default=120)
    base_currency = models.CharField(max_length=3, default="ETB")
    tin = models.CharField("Company TIN", max_length=30, blank=True)
    prices_include_tax = models.BooleanField(default=False)
    rent_vat_absorbed = models.BooleanField(default=False, help_text="Rent invoices: the tenant pays exactly the agreed rent; VAT is worked out on it and paid to the tax authority by the landlord out of it (agreed 10,000 at 15%: income 8,500, VAT 1,500)")
    vat_mode = models.CharField(max_length=20, default="unset", choices=[("unset", "Not decided yet"), ("registered", "VAT-registered"), ("not_registered", "Not VAT-registered")],
                                help_text="Invoicing is blocked until the company states whether it charges VAT (and, if so, a VAT rate exists)")
    wht_mode = models.CharField(max_length=10, default="manual", choices=[("manual", "Typed by the user"), ("automatic", "Worked out by the system from the withholding rates")],
                                help_text="Withholding tax on supplier payments (and the limit on tenant withholding). Automatic: the system applies the rates and thresholds below; nobody types the amount")
    wht_supplier_code = models.CharField(max_length=30, blank=True, help_text="Code of the withholding rate (Tax rates) used for supplier payments; empty = the rate in force")
    wht_tenant_code = models.CharField(max_length=30, blank=True, help_text="Code of the withholding rate that limits what a tenant may withhold from rent; empty = the rate in force")
    wht_no_tin_percent = models.DecimalField(max_digits=5, decimal_places=2, default=30, help_text="Withholding percent on a supplier that has no TIN (taken on the amount excluding VAT)")
    wht_allow_override = models.BooleanField(default=False, help_text="Automatic mode: allow a finance user to type a different withholding amount")
    manual_journal_no_self_post = models.BooleanField(default=False, help_text="The person who wrote a manual journal cannot post it: a second person must (maker-checker)")
    seeded_events = models.JSONField(default=list, blank=True)
    setup_completed = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization"], name="uniq_acc_settings")]


class BankAccount(OrgScopedModel):
    """One of the company's own bank (or mobile-money) accounts. Each has its own ledger account, so receipts and payments land on the right
    bank. A payment that names no account uses the default one."""
    name = models.CharField(max_length=120, help_text="Short name people pick, e.g. 'CBE Birr - main'")
    bank_name = models.CharField(max_length=120, blank=True)
    account_number = models.CharField(max_length=60, blank=True)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="bank_accounts", help_text="Ledger account (an asset account) that this bank account posts to")
    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    show_on_invoices = models.BooleanField(default=True, help_text="Print this account in the 'Pay to' list on invoices")
    notes = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-is_default", "name"]
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="uniq_bankaccount_name")]

    def __str__(self):
        return self.name

    def save(self, *a, **k):
        super().save(*a, **k)
        if self.is_default:                                           # only one default
            BankAccount.objects.filter(organization=self.organization, is_default=True).exclude(pk=self.pk).update(is_default=False)


class BankReconciliation(OrgScopedModel):
    """One completed reconciliation of one bank account against its statement: the ledger lines the bank has cleared up to the statement date."""
    bank_account = models.ForeignKey(BankAccount, on_delete=models.PROTECT, related_name="reconciliations")
    statement_date = models.DateField()
    statement_balance = models.DecimalField(max_digits=18, decimal_places=2)
    opening_balance = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0"), help_text="Cleared balance before this reconciliation")
    note = models.CharField(max_length=300, blank=True)
    completed_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    completed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-statement_date", "-id"]

    def __str__(self):
        return f"{self.bank_account} {self.statement_date}"


class ClearedLine(models.Model):
    """A journal line the bank has cleared. A line can be cleared once; undoing the latest reconciliation frees its lines."""
    line = models.OneToOneField(JournalLine, on_delete=models.PROTECT, related_name="cleared")
    reconciliation = models.ForeignKey(BankReconciliation, on_delete=models.CASCADE, related_name="cleared_lines")


class PostingRule(OrgScopedModel):
    """Which accounts a business transaction hits. The posting service picks the most specific active rule
    whose conditions match the transaction. Active rules are never edited: a change is a new version."""
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING = "pending", "Waiting for approval"
        ACTIVE = "active", "Active"
        REJECTED = "rejected", "Rejected"
        RETIRED = "retired", "Retired"

    event = models.CharField(max_length=60, db_index=True)
    name = models.CharField(max_length=200)
    description = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    priority = models.IntegerField(default=0, help_text="Higher wins when two rules are equally specific")
    conditions = models.JSONField(default=dict, blank=True,
                                  help_text="building, floor, unit, warehouse, item_group, project, cost_center, purpose, tax_category")
    effective_from = models.DateField(null=True, blank=True)
    effective_to = models.DateField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    supersedes = models.PositiveIntegerField(null=True, blank=True)
    is_default = models.BooleanField(default=False, help_text="Installed with the system; you may copy and change it")
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    submitted_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["event", "-priority", "id"]
        indexes = [models.Index(fields=["organization", "event", "status"])]

    def __str__(self):
        return f"{self.event}: {self.name} v{self.version}"


class PostingRuleLine(models.Model):
    class Side(models.TextChoices):
        DEBIT = "debit", "Debit"
        CREDIT = "credit", "Credit"

    rule = models.ForeignKey(PostingRule, on_delete=models.CASCADE, related_name="lines")
    side = models.CharField(max_length=6, choices=Side.choices)
    role = models.CharField(max_length=40, help_text="Which amount of the transaction this line carries")
    account = models.ForeignKey(Account, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    account_key = models.CharField(max_length=60, blank=True, help_text="Default-account key; used when no account is chosen")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]


class ConfigChange(OrgScopedModel):
    """Append-only history of every change to accounting configuration."""
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    kind = models.CharField(max_length=40)
    target = models.CharField(max_length=200)
    action = models.CharField(max_length=40)
    before = models.JSONField(default=dict, blank=True)
    after = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]

    def save(self, *a, **k):
        if self.pk:
            raise AccountingError("Configuration history is append-only.")
        super().save(*a, **k)

    def delete(self, *a, **k):
        raise AccountingError("Configuration history cannot be deleted.")
