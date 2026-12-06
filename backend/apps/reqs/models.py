from django.db import models

from apps.core.models import OrgScopedModel, User

TYPES = [("purchase", "Purchase request"), ("material", "Material or store request"), ("transfer", "Stock transfer request"), ("payment", "Payment request"),
         ("service", "Service or maintenance request"), ("asset", "Asset request"), ("custom", "Other request")]
# who decides when the company has not set a workflow for the type (role code); a workflow in System administration overrides this
DEFAULT_APPROVER = {"purchase": "finance_manager", "material": "storekeeper", "transfer": "storekeeper", "payment": "finance_manager",
                    "service": "property_manager", "asset": "finance_manager", "custom": "company_admin"}


class Request(OrgScopedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Waiting for approval"
        APPROVED = "approved", "Approved"
        PARTLY = "partly", "Partly fulfilled"
        FULFILLED = "fulfilled", "Fulfilled"
        REJECTED = "rejected", "Rejected"
        RETURNED = "returned", "Returned for changes"
        CANCELLED = "cancelled", "Cancelled"
        CLOSED = "closed", "Closed"

    number = models.CharField(max_length=30)
    kind = models.CharField(max_length=14, choices=TYPES, default="purchase")
    title = models.CharField(max_length=200)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    source = models.CharField(max_length=14, default="staff", help_text="staff | low_stock | work_order | portal")
    requester = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    department = models.CharField(max_length=80, blank=True)
    outlet = models.ForeignKey("hotel.Outlet", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    warehouse = models.ForeignKey("procurement.Warehouse", null=True, blank=True, on_delete=models.SET_NULL, related_name="+", help_text="Store the goods are taken from")
    to_warehouse = models.ForeignKey("procurement.Warehouse", null=True, blank=True, on_delete=models.SET_NULL, related_name="+", help_text="Store the goods go to")
    project = models.ForeignKey("construction.Project", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    unit = models.ForeignKey("properties.Unit", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    needed_by = models.DateField(null=True, blank=True)
    justification = models.TextField(blank=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=0, help_text="Estimated total")
    approver_role = models.CharField(max_length=60, blank=True)
    decided_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="uniq_request_number")]
        indexes = [models.Index(fields=["organization", "status"])]


class RequestLine(OrgScopedModel):
    request = models.ForeignKey(Request, on_delete=models.CASCADE, related_name="lines")
    item = models.ForeignKey("procurement.StockItem", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    description = models.CharField(max_length=250, blank=True)
    qty = models.DecimalField(max_digits=14, decimal_places=3, default=1)
    unit = models.CharField(max_length=15, blank=True)
    est_price = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    fulfilled_qty = models.DecimalField(max_digits=14, decimal_places=3, default=0)

    class Meta:
        ordering = ["id"]


class RequestLink(OrgScopedModel):
    """What fulfilled the request: a purchase order, a stock issue, a transfer, a work order ..."""
    request = models.ForeignKey(Request, on_delete=models.CASCADE, related_name="links")
    kind = models.CharField(max_length=20)
    ref_id = models.IntegerField(null=True, blank=True)
    ref_no = models.CharField(max_length=60, blank=True)
    note = models.CharField(max_length=250, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


class RequestEvent(OrgScopedModel):
    """The timeline: who did what to the request and when."""
    request = models.ForeignKey(Request, on_delete=models.CASCADE, related_name="events")
    action = models.CharField(max_length=30)
    by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    note = models.CharField(max_length=300, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
