from django.db import models

from apps.core.models import OrgScopedModel, User


class LeaseFnbTerms(OrgScopedModel):
    """The food & beverage annex of a lease: what the operator may do, how rent follows sales, and the licences that must stay valid."""
    class Rent(models.TextChoices):
        FIXED = "fixed", "Fixed rent"
        PERCENT = "percent", "Percentage of turnover"
        GREATER = "greater", "Greater of fixed rent and percentage"

    outlet = models.OneToOneField("hotel.Outlet", on_delete=models.CASCADE, related_name="terms")
    permitted_use = models.CharField(max_length=250, blank=True)
    rent_model = models.CharField(max_length=10, choices=Rent.choices, default=Rent.FIXED)
    percent_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0, help_text="% of net turnover")
    min_guarantee = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text="Minimum rent per month")
    reporting = models.CharField(max_length=10, default="monthly", help_text="daily | weekly | monthly")
    licence_no = models.CharField(max_length=60, blank=True)
    licence_expiry = models.DateField(null=True, blank=True)
    insurance_expiry = models.DateField(null=True, blank=True)
    fitout_deposit = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    utilities_note = models.CharField(max_length=250, blank=True)
    software_fee = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text="Monthly fee for using the landlord's system")
    revenue_share_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0, help_text="Concession: % of sales kept by the landlord")
    data_owner = models.CharField(max_length=10, default="operator", help_text="operator | landlord")
    termination_notice_days = models.IntegerField(default=30)
    notes = models.TextField(blank=True)


class SalesDeclaration(OrgScopedModel):
    """Turnover a tenant-run outlet reports for a period; the rent is worked out from it."""
    outlet = models.ForeignKey("hotel.Outlet", on_delete=models.CASCADE, related_name="declarations")
    period_start = models.DateField()
    period_end = models.DateField()
    gross_sales = models.DecimalField(max_digits=14, decimal_places=2)
    note = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, default="submitted", help_text="submitted | accepted | disputed")
    declared_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    rent_due = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    fees_due = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text="Software fee and revenue share")
    invoice = models.ForeignKey("billing.Invoice", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-period_end", "-id"]


class MenuCategory(OrgScopedModel):
    outlet = models.ForeignKey("hotel.Outlet", on_delete=models.CASCADE, related_name="categories")
    name = models.CharField(max_length=80)
    station = models.CharField(max_length=10, default="kitchen", help_text="kitchen | bar")
    sort = models.IntegerField(default=0)

    class Meta:
        ordering = ["sort", "name"]


class MenuItem(OrgScopedModel):
    outlet = models.ForeignKey("hotel.Outlet", on_delete=models.CASCADE, related_name="menu")
    category = models.ForeignKey(MenuCategory, null=True, blank=True, on_delete=models.SET_NULL, related_name="items")
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=250, blank=True)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    available = models.BooleanField(default=True)
    guest_orderable = models.BooleanField(default=True, help_text="Show on the guest portal")
    sort = models.IntegerField(default=0)

    class Meta:
        ordering = ["category__sort", "sort", "name"]


class Recipe(OrgScopedModel):
    """What one portion of a menu item uses from stock; selling it takes these quantities out of the outlet's store."""
    item = models.OneToOneField(MenuItem, on_delete=models.CASCADE, related_name="recipe")
    portions = models.DecimalField(max_digits=8, decimal_places=2, default=1)


class RecipeLine(OrgScopedModel):
    recipe = models.ForeignKey(Recipe, on_delete=models.CASCADE, related_name="lines")
    stock_item = models.ForeignKey("procurement.StockItem", on_delete=models.PROTECT, related_name="+")
    qty = models.DecimalField(max_digits=12, decimal_places=4)


class DiningTable(OrgScopedModel):
    outlet = models.ForeignKey("hotel.Outlet", on_delete=models.CASCADE, related_name="tables")
    code = models.CharField(max_length=20)
    seats = models.IntegerField(default=4)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["outlet", "code"], name="uniq_table_code")]


class OutletShift(OrgScopedModel):
    outlet = models.ForeignKey("hotel.Outlet", on_delete=models.CASCADE, related_name="shifts")
    opened_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    opened_at = models.DateTimeField(auto_now_add=True)
    opening_float = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    closed_at = models.DateTimeField(null=True, blank=True)
    counted_cash = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    expected_cash = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    variance = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-id"]


class FnbOrder(OrgScopedModel):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        PAID = "paid", "Paid"
        VOID = "void", "Void"

    outlet = models.ForeignKey("hotel.Outlet", on_delete=models.PROTECT, related_name="orders")
    number = models.CharField(max_length=30)
    kind = models.CharField(max_length=10, default="dine_in", help_text="dine_in | takeaway | room")
    table = models.ForeignKey(DiningTable, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reservation = models.ForeignKey("hotel.Reservation", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    source = models.CharField(max_length=10, default="staff", help_text="staff | guest")
    status = models.CharField(max_length=6, choices=Status.choices, default=Status.OPEN)
    guests = models.IntegerField(default=1)
    note = models.CharField(max_length=250, blank=True)
    shift = models.ForeignKey(OutletShift, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders")
    opened_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    opened_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    service_charge = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    tip = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    client_ref = models.CharField(max_length=60, blank=True, help_text="Set by a till that worked offline; makes syncing safe to repeat")
    receipt_no = models.CharField(max_length=40, blank=True)
    fiscal_ref = models.CharField(max_length=60, blank=True, help_text="Number printed by the fiscal machine")
    printed_count = models.IntegerField(default=0)

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="uniq_fnborder_number"),
                       models.UniqueConstraint(fields=["organization", "client_ref"], condition=~models.Q(client_ref=""), name="uniq_fnborder_clientref")]


class FnbOrderLine(OrgScopedModel):
    order = models.ForeignKey(FnbOrder, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey(MenuItem, null=True, on_delete=models.SET_NULL, related_name="+")
    name = models.CharField(max_length=120)
    qty = models.IntegerField(default=1)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    note = models.CharField(max_length=200, blank=True)
    station = models.CharField(max_length=10, default="kitchen")
    status = models.CharField(max_length=10, default="new", help_text="new | sent | preparing | ready | served | void")
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["id"]


class FnbPayment(OrgScopedModel):
    order = models.ForeignKey(FnbOrder, on_delete=models.CASCADE, related_name="payments")
    method = models.CharField(max_length=10, help_text="cash | card | mobile | room")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    reference = models.CharField(max_length=80, blank=True)
    sale = models.ForeignKey("hotel.OutletSale", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    charge = models.ForeignKey("hotel.FolioCharge", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
