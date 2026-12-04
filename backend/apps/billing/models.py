from django.db import models
from django.db.models import Q

from apps.core.models import OrgScopedModel, User


class Invoice(OrgScopedModel):
    class Kind(models.TextChoices):
        INVOICE = "invoice", "Invoice"
        CREDIT_NOTE = "credit_note", "Credit note"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        PAID = "paid", "Paid"
        VOID = "void", "Void"

    number = models.CharField(max_length=30)
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.INVOICE)
    tenant = models.ForeignKey("leasing.Tenant", on_delete=models.PROTECT, related_name="invoices")
    lease = models.ForeignKey("leasing.Lease", null=True, blank=True, on_delete=models.PROTECT, related_name="invoices")
    original_invoice = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="credit_notes")
    issue_date = models.DateField()
    due_date = models.DateField()
    subtotal = models.DecimalField(max_digits=16, decimal_places=2)
    tax_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=16, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN)
    void_reason = models.CharField(max_length=300, blank=True)
    memo = models.CharField(max_length=300, blank=True)
    journal = models.ForeignKey("accounting.JournalEntry", null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-issue_date", "-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="uniq_invoice_number")]
        indexes = [models.Index(fields=["organization", "tenant", "status"])]

    @property
    def balance(self):
        return self.total - self.amount_paid


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    description = models.CharField(max_length=300)
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    tax_percent = models.DecimalField(max_digits=7, decimal_places=4, default=0)
    tax_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    account_key = models.CharField(max_length=60, default="rental_income")


class Payment(OrgScopedModel):
    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        BANK = "bank_transfer", "Bank transfer"
        CHEQUE = "cheque", "Cheque"
        POS = "pos", "POS"
        TELEBIRR = "telebirr", "Telebirr"
        OTHER = "other", "Other"

    class Purpose(models.TextChoices):
        RENT = "rent", "Rent / invoices"
        DEPOSIT = "deposit", "Security deposit"
        ADVANCE = "advance", "Advance rent"

    number = models.CharField(max_length=30)
    tenant = models.ForeignKey("leasing.Tenant", on_delete=models.PROTECT, related_name="payments")
    lease = models.ForeignKey("leasing.Lease", null=True, blank=True, on_delete=models.PROTECT, related_name="payments")
    date = models.DateField()
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    method = models.CharField(max_length=15, choices=Method.choices, default=Method.CASH)
    reference = models.CharField(max_length=100, blank=True)
    purpose = models.CharField(max_length=10, choices=Purpose.choices, default=Purpose.RENT)
    withheld = models.DecimalField(max_digits=16, decimal_places=2, default=0,
                                   help_text="Tax the tenant withheld from this payment (part of 'amount'; not received in cash)")
    allocated = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    memo = models.CharField(max_length=300, blank=True)
    voided = models.BooleanField(default=False, help_text="Cancelled by a void: kept for the record, no longer counts")
    void_reason = models.CharField(max_length=300, blank=True)
    journal = models.ForeignKey("accounting.JournalEntry", null=True, on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(withheld__gte=0) & models.Q(withheld__lt=models.F("amount")), name="payment_withheld_valid"),
            models.UniqueConstraint(fields=["organization", "number"], name="uniq_payment_number"),
            models.UniqueConstraint(fields=["organization", "method", "reference"], condition=~Q(reference=""),
                                    name="uniq_payment_reference"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="payment_positive"),
        ]

    @property
    def unallocated(self):
        return self.amount - self.allocated if self.purpose == self.Purpose.RENT and not self.voided else 0


class Allocation(models.Model):
    """Applies a payment (or a credit note) to an invoice."""
    payment = models.ForeignKey(Payment, null=True, blank=True, on_delete=models.PROTECT, related_name="allocations")
    credit_note = models.ForeignKey(Invoice, null=True, blank=True, on_delete=models.PROTECT, related_name="credit_allocations")
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="allocations")
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    date = models.DateField(null=True, blank=True, help_text="The day this settlement took effect (for statements and 'as of' reports)")

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="allocation_positive")]


class PenaltyPolicy(OrgScopedModel):
    """Late-payment rule. Entirely configurable data - the system ships with NO default policy (no policy = no penalties).
    Check the correct rate and legal basis with your lease contracts and legal advisor."""
    name = models.CharField(max_length=100)
    grace_days = models.PositiveIntegerField(default=0, help_text="Days after the due date before the first penalty")
    percent_per_period = models.DecimalField(max_digits=7, decimal_places=3, help_text="% of the unpaid balance charged each period")
    period_days = models.PositiveIntegerField(default=30)
    cap_percent = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True,
                                      help_text="Maximum total penalty per invoice, as % of the invoice total (empty = no cap)")
    vat_applicable = models.BooleanField(default=False)
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(period_days__gt=0) & Q(percent_per_period__gt=0), name="penalty_policy_positive")]


class Penalty(OrgScopedModel):
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="penalties")
    period_index = models.PositiveIntegerField()
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    tax_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    penalty_invoice = models.ForeignKey(Invoice, null=True, on_delete=models.PROTECT, related_name="penalty_rows")
    waived = models.BooleanField(default=False)
    waive_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["invoice", "period_index"], name="uniq_penalty_period")]
