import builtins
from django.db import models
from django.db.models import Q

from apps.core.models import OrgScopedModel, User


class Supplier(OrgScopedModel):
    name = models.CharField(max_length=200)
    tin = models.CharField("TIN", max_length=30, blank=True)
    contact_person = models.CharField(max_length=150, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    address = models.CharField(max_length=300, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="uniq_supplier_name")]

    def __str__(self):
        return self.name


class ItemGroup(OrgScopedModel):
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=150)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_itemgroup_code")]

    def __str__(self):
        return self.name


class Warehouse(OrgScopedModel):
    """A store. It belongs to the company and may be tied to a building and a floor."""
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=150)
    building = models.ForeignKey("properties.Building", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    floor = models.ForeignKey("properties.Floor", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    is_active = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_warehouse_code")]

    def __str__(self):
        return self.name


class StockItem(OrgScopedModel):
    group = models.ForeignKey(ItemGroup, null=True, blank=True, on_delete=models.PROTECT, related_name="items")
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=200)
    uom = models.CharField("unit of measure", max_length=15, default="pcs")
    reorder_level = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    qty_on_hand = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    stock_value = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_item_code"),
                       models.CheckConstraint(condition=Q(qty_on_hand__gte=0), name="stock_non_negative")]

    @builtins.property
    def avg_cost(self):
        return (self.stock_value / self.qty_on_hand) if self.qty_on_hand else 0


class StockLevel(OrgScopedModel):
    """Quantity and value of one item in one warehouse (weighted-average valuation). The item totals are the sum of its levels."""
    item = models.ForeignKey(StockItem, on_delete=models.PROTECT, related_name="levels")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="levels")
    qty = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    value = models.DecimalField(max_digits=16, decimal_places=2, default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["item", "warehouse"], name="uniq_stocklevel"),
                       models.CheckConstraint(condition=Q(qty__gte=0), name="stocklevel_non_negative")]


class StockLayer(OrgScopedModel):
    """A batch of stock received at one cost (FIFO valuation). Issues consume the oldest layer first."""
    item = models.ForeignKey(StockItem, on_delete=models.PROTECT, related_name="layers")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="layers")
    received_on = models.DateField()
    qty_left = models.DecimalField(max_digits=14, decimal_places=3)
    value_left = models.DecimalField(max_digits=16, decimal_places=2)
    source = models.CharField(max_length=30, blank=True)

    class Meta:
        ordering = ["received_on", "id"]
        indexes = [models.Index(fields=["item", "warehouse", "received_on"])]


class PurchaseOrder(OrgScopedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"
        PART = "part_received", "Partly received"
        RECEIVED = "received", "Fully received"
        CANCELLED = "cancelled", "Cancelled"

    number = models.CharField(max_length=30)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="orders")
    date = models.DateField()
    expected_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.DRAFT)
    property = models.ForeignKey("properties.Property", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    building = models.ForeignKey("properties.Building", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    warehouse = models.ForeignKey(Warehouse, null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                                  help_text="Where stock lines of this order are received")
    project = models.ForeignKey("construction.Project", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    expense_key = models.CharField(max_length=40, default="maintenance_expense",
                                   help_text="Account mapping key charged for non-stock lines (ignored when a project is set)")
    memo = models.CharField(max_length=300, blank=True)
    received_value = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    billed_value = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    approved_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="uniq_po_number")]

    def save(self, *a, **k):
        self.organization_id = self.supplier.organization_id
        super().save(*a, **k)

    @builtins.property
    def total(self):
        return sum((l.qty * l.unit_price for l in self.lines.all()), 0)


class POLine(OrgScopedModel):
    po = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey(StockItem, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    description = models.CharField(max_length=300)
    qty = models.DecimalField(max_digits=14, decimal_places=3)
    unit_price = models.DecimalField(max_digits=14, decimal_places=4)
    received_qty = models.DecimalField(max_digits=14, decimal_places=3, default=0)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(qty__gt=0) & Q(unit_price__gte=0), name="poline_positive"),
                       models.CheckConstraint(condition=Q(received_qty__lte=models.F("qty")), name="poline_not_overreceived")]

    def save(self, *a, **k):
        self.organization_id = self.po.organization_id
        super().save(*a, **k)


class GoodsReceipt(OrgScopedModel):
    number = models.CharField(max_length=30)
    po = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="receipts")
    date = models.DateField()
    value = models.DecimalField(max_digits=16, decimal_places=2)
    journal = models.ForeignKey("accounting.JournalEntry", null=True, on_delete=models.PROTECT, related_name="+")
    received_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="uniq_grn_number")]


class StockMovement(OrgScopedModel):
    item = models.ForeignKey(StockItem, on_delete=models.PROTECT, related_name="movements")
    warehouse = models.ForeignKey(Warehouse, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    journal = models.ForeignKey("accounting.JournalEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    project = models.ForeignKey("construction.Project", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    date = models.DateField()
    kind = models.CharField(max_length=20)  # receipt | issue | return | transfer_out | transfer_in | opening | gain | loss | damaged | expired | landed
    qty = models.DecimalField(max_digits=14, decimal_places=3)  # signed
    value = models.DecimalField(max_digits=16, decimal_places=2)  # signed
    reference = models.CharField(max_length=100, blank=True)
    reason = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-date", "-id"]


class SupplierBill(OrgScopedModel):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        PAID = "paid", "Paid"

    number = models.CharField(max_length=30)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="bills")
    supplier_ref = models.CharField(max_length=60, blank=True, help_text="The supplier's own invoice number")
    po = models.ForeignKey(PurchaseOrder, null=True, blank=True, on_delete=models.PROTECT, related_name="bills")
    date = models.DateField()
    due_date = models.DateField()
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    input_vat = models.DecimalField(max_digits=16, decimal_places=2, default=0, help_text="VAT included in 'amount' that you can reclaim")
    amount_paid = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    status = models.CharField(max_length=6, choices=Status.choices, default=Status.OPEN)
    memo = models.CharField(max_length=300, blank=True)
    journal = models.ForeignKey("accounting.JournalEntry", null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="uniq_bill_number"),
                       models.UniqueConstraint(fields=["organization", "supplier", "supplier_ref"], condition=~Q(supplier_ref=""),
                                               name="uniq_supplier_invoice"),
                       models.CheckConstraint(condition=Q(amount__gt=0), name="bill_positive"),
                       models.CheckConstraint(condition=Q(input_vat__gte=0) & Q(input_vat__lt=models.F("amount")), name="bill_vat_valid")]

    @builtins.property
    def balance(self):
        return self.amount - self.amount_paid


class SupplierPayment(OrgScopedModel):
    number = models.CharField(max_length=30)
    bill = models.ForeignKey(SupplierBill, on_delete=models.PROTECT, related_name="payments")
    date = models.DateField()
    amount = models.DecimalField(max_digits=16, decimal_places=2, help_text="Amount of the bill settled (cash paid + tax withheld)")
    withholding = models.DecimalField(max_digits=16, decimal_places=2, default=0, help_text="Tax withheld from the supplier and owed to the tax authority")
    method = models.CharField(max_length=14, default="bank_transfer")
    reference = models.CharField(max_length=60, blank=True)
    journal = models.ForeignKey("accounting.JournalEntry", null=True, on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    voided = models.BooleanField(default=False, help_text="Cancelled by a void: kept for the record, no longer counts")
    void_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="uniq_spay_number"),
                       models.CheckConstraint(condition=Q(withholding__gte=0) & Q(withholding__lt=models.F("amount")), name="spay_wht_valid"),
                       models.UniqueConstraint(fields=["organization", "method", "reference"], condition=~Q(reference=""),
                                               name="uniq_spay_reference"),
                       models.CheckConstraint(condition=Q(amount__gt=0), name="spay_positive")]


class WithholdingRemittance(OrgScopedModel):
    """Payment of withheld tax to the tax authority (clears Withholding tax payable)."""
    number = models.CharField(max_length=30)
    date = models.DateField()
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    method = models.CharField(max_length=14, default="bank_transfer")
    reference = models.CharField(max_length=60, blank=True)
    journal = models.ForeignKey("accounting.JournalEntry", null=True, on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="uniq_whtrem_number"),
                       models.CheckConstraint(condition=Q(amount__gt=0), name="whtrem_positive")]


class LandedCost(OrgScopedModel):
    """Freight, duty or handling added to the value of goods already received on a goods receipt."""
    grn = models.ForeignKey(GoodsReceipt, on_delete=models.PROTECT, related_name="landed_costs")
    date = models.DateField()
    description = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    journal = models.ForeignKey("accounting.JournalEntry", null=True, on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="landed_positive")]


class SupplierAdvance(OrgScopedModel):
    """Money paid to a supplier before a bill exists. Held as an asset until applied to bills."""
    number = models.CharField(max_length=30)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="advances")
    date = models.DateField()
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    applied = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    method = models.CharField(max_length=15, default="bank_transfer")
    reference = models.CharField(max_length=100, blank=True)
    journal = models.ForeignKey("accounting.JournalEntry", null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="uniq_sadv_number"),
                       models.CheckConstraint(condition=Q(amount__gt=0) & Q(applied__gte=0) & Q(applied__lte=models.F("amount")), name="sadv_valid")]

    @builtins.property
    def balance(self):
        return self.amount - self.applied


class PurchaseReturn(OrgScopedModel):
    """Goods sent back to the supplier after receipt."""
    number = models.CharField(max_length=30)
    po = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="returns")
    date = models.DateField()
    value = models.DecimalField(max_digits=16, decimal_places=2)
    reason = models.CharField(max_length=200, blank=True)
    journal = models.ForeignKey("accounting.JournalEntry", null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="uniq_pret_number")]
