from django.db import models
from django.db.models import Q

from apps.core.exceptions import DomainError
from apps.core.models import OrgScopedModel, User

ACTIVE_RES = ("reserved", "checked_in")


class Hotel(OrgScopedModel):
    property = models.ForeignKey("properties.Property", on_delete=models.PROTECT, related_name="hotels")
    building = models.ForeignKey("properties.Building", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    floor = models.ForeignKey("properties.Floor", null=True, blank=True, on_delete=models.PROTECT, related_name="+", help_text="Main floor (e.g. reception)")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=200)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_hotel_code")]

    def save(self, *a, **k):
        self.organization_id = self.property.organization_id
        super().save(*a, **k)


class RoomType(OrgScopedModel):
    hotel = models.ForeignKey(Hotel, on_delete=models.PROTECT, related_name="room_types")
    name = models.CharField(max_length=80)
    base_rate = models.DecimalField(max_digits=12, decimal_places=2)
    max_occupancy = models.PositiveIntegerField(default=2)
    description = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["hotel", "name"], name="uniq_roomtype")]

    def save(self, *a, **k):
        self.organization_id = self.hotel.organization_id
        super().save(*a, **k)


class Room(OrgScopedModel):
    class Status(models.TextChoices):
        AVAILABLE = "available", "Available (clean)"
        DIRTY = "dirty", "Dirty"
        CLEANING = "cleaning", "Cleaning"
        INSPECTED = "inspected", "Inspected"
        MAINTENANCE = "maintenance", "Under maintenance"
        OUT_OF_ORDER = "out_of_order", "Out of order"
        BLOCKED = "blocked", "Blocked"

    hotel = models.ForeignKey(Hotel, on_delete=models.PROTECT, related_name="rooms")
    floor = models.ForeignKey("properties.Floor", on_delete=models.PROTECT, related_name="rooms")
    room_type = models.ForeignKey(RoomType, on_delete=models.PROTECT, related_name="rooms")
    number = models.CharField(max_length=20)
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.AVAILABLE)
    occupied = models.BooleanField(default=False)
    bed_configuration = models.CharField(max_length=80, blank=True)
    area_sqm = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)

    NOT_SELLABLE = ("maintenance", "out_of_order", "blocked")
    READY = ("available", "inspected")

    class Meta:
        ordering = ["number"]
        constraints = [models.UniqueConstraint(fields=["hotel", "number"], name="uniq_room_number")]

    def save(self, *a, **k):
        self.organization_id = self.hotel.organization_id
        super().save(*a, **k)


class Guest(OrgScopedModel):
    full_name = models.CharField(max_length=200)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    nationality = models.CharField(max_length=60, blank=True)
    id_type = models.CharField(max_length=30, blank=True)
    id_number = models.CharField(max_length=50, blank=True)
    address = models.CharField(max_length=300, blank=True)
    emergency_contact = models.CharField(max_length=200, blank=True)
    preferences = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["full_name"]


class Reservation(OrgScopedModel):
    class Status(models.TextChoices):
        RESERVED = "reserved", "Reserved"
        CHECKED_IN = "checked_in", "Checked in"
        CHECKED_OUT = "checked_out", "Checked out"
        CANCELLED = "cancelled", "Cancelled"
        NO_SHOW = "no_show", "No-show"

    class Source(models.TextChoices):
        DIRECT = "direct", "Direct"
        WALK_IN = "walk_in", "Walk-in"
        CORPORATE = "corporate", "Corporate"
        AGENCY = "agency", "Travel agency"
        PHONE = "phone", "Phone"

    number = models.CharField(max_length=30)
    hotel = models.ForeignKey(Hotel, on_delete=models.PROTECT, related_name="reservations")
    guest = models.ForeignKey(Guest, on_delete=models.PROTECT, related_name="reservations")
    room_type = models.ForeignKey(RoomType, on_delete=models.PROTECT, related_name="reservations")
    room = models.ForeignKey(Room, null=True, blank=True, on_delete=models.PROTECT, related_name="reservations")
    check_in = models.DateField()
    check_out = models.DateField()
    adults = models.PositiveIntegerField(default=1)
    children = models.PositiveIntegerField(default=0)
    rate = models.DecimalField(max_digits=12, decimal_places=2, help_text="per night, tax-exclusive")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.RESERVED)
    source = models.CharField(max_length=12, choices=Source.choices, default=Source.DIRECT)
    company = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)
    deposit_applied = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    actual_check_in = models.DateTimeField(null=True, blank=True)
    actual_check_out = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-check_in", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="uniq_reservation_number"),
            models.CheckConstraint(condition=Q(check_out__gt=models.F("check_in")), name="reservation_dates_valid"),
        ]
        indexes = [models.Index(fields=["hotel", "check_in", "check_out"])]

    @property
    def nights(self):
        return (self.check_out - self.check_in).days

    def save(self, *a, **k):
        self.organization_id = self.hotel.organization_id
        if self.room_id and self.status in ACTIVE_RES:
            clash = Reservation.objects.filter(room_id=self.room_id, status__in=ACTIVE_RES,
                                               check_in__lt=self.check_out, check_out__gt=self.check_in
                                               ).exclude(pk=self.pk).first()
            if clash:
                raise DomainError(f"Room {self.room.number} is already booked {clash.check_in}–{clash.check_out} "
                                  f"({clash.number}).")
        super().save(*a, **k)


class FolioCharge(OrgScopedModel):
    class Kind(models.TextChoices):
        ROOM = "room", "Room charge"
        FNB = "food_beverage", "Food & beverage"
        LAUNDRY = "laundry", "Laundry"
        MINIBAR = "minibar", "Minibar"
        PARKING = "parking", "Parking"
        CONFERENCE = "conference", "Conference"
        SPA = "spa", "Spa"
        OTHER = "other", "Other"

    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="charges")
    date = models.DateField()
    kind = models.CharField(max_length=14, choices=Kind.choices)
    description = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    journal = models.ForeignKey("accounting.JournalEntry", null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["date", "id"]
        constraints = [models.UniqueConstraint(fields=["reservation", "date"], condition=Q(kind="room"),
                                               name="one_room_charge_per_night")]

    @property
    def total(self):
        return self.amount + self.tax_amount


class FolioPayment(OrgScopedModel):
    class Kind(models.TextChoices):
        DEPOSIT = "deposit", "Deposit"
        PAYMENT = "payment", "Payment"
        REFUND = "refund", "Refund"
        FORFEIT = "forfeit", "Forfeited"

    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="payments")
    date = models.DateField()
    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.PAYMENT)
    method = models.CharField(max_length=15, default="cash")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    reference = models.CharField(max_length=100, blank=True)
    receipt_no = models.CharField(max_length=30)
    journal = models.ForeignKey("accounting.JournalEntry", null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["date", "id"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="folio_payment_positive"),
            models.UniqueConstraint(fields=["organization", "receipt_no"], name="uniq_folio_receipt"),
            models.UniqueConstraint(fields=["organization", "method", "reference"], condition=~Q(reference=""),
                                    name="uniq_folio_reference"),
        ]


class HousekeepingTask(OrgScopedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        IN_PROGRESS = "in_progress", "In progress"
        DONE = "done", "Done"

    room = models.ForeignKey(Room, on_delete=models.PROTECT, related_name="tasks")
    date = models.DateField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    notes = models.CharField(max_length=300, blank=True)
    assigned_to = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["status", "-date", "id"]


class Outlet(OrgScopedModel):
    """A cafe, restaurant, spa, laundry or any other service outlet. It belongs to the company and sits in a building (and floor)."""
    class Kind(models.TextChoices):
        CAFE = "cafe", "Cafe"
        RESTAURANT = "restaurant", "Restaurant"
        BAR = "bar", "Bar"
        SPA = "spa", "Spa / wellness"
        LAUNDRY = "laundry", "Laundry"
        PARKING = "parking", "Parking"
        SERVICE = "service", "Other service"

    code = models.CharField(max_length=20)
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=30, default=Kind.CAFE)   # open pick-list
    building = models.ForeignKey("properties.Building", on_delete=models.PROTECT, related_name="outlets")
    floor = models.ForeignKey("properties.Floor", null=True, blank=True, on_delete=models.PROTECT, related_name="outlets")
    hotel = models.ForeignKey(Hotel, null=True, blank=True, on_delete=models.PROTECT, related_name="outlets")
    cost_center = models.ForeignKey("accounting.CostCenter", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    revenue_key = models.CharField(max_length=60, default="fnb_revenue", help_text="Default-account key credited with this outlet's sales")
    is_active = models.BooleanField(default=True)
    # food & beverage management: who runs it, and the switches that turn the full system on
    operator_type = models.CharField(max_length=14, default="owner", choices=[("owner", "Run by the company"), ("tenant", "Run by a tenant"), ("concession", "Concession (landlord supplies, operator runs)")])
    lease = models.ForeignKey("leasing.Lease", null=True, blank=True, on_delete=models.PROTECT, related_name="outlets",
                              help_text="The lease of the tenant or concession holder who runs this outlet")
    warehouse = models.ForeignKey("procurement.Warehouse", null=True, blank=True, on_delete=models.PROTECT, related_name="+",
                                  help_text="Store the kitchen or bar takes ingredients from")
    fnb_enabled = models.BooleanField(default=False, help_text="Use menus, tables, orders and kitchen screens for this outlet")
    service_charge_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    opening_hours = models.CharField(max_length=120, blank=True)
    fiscal_mode = models.CharField(max_length=10, default="none", choices=[("none", "Plain receipt"), ("manual", "Fiscal machine receipt number is required")],
                                   help_text="manual: the cashier must type the number printed by the fiscal machine before an order can be closed")

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_outlet_code")]

    def save(self, *a, **k):
        self.organization_id = self.building.organization_id
        super().save(*a, **k)

    def __str__(self):
        return self.name


class OutletSale(OrgScopedModel):
    number = models.CharField(max_length=30)
    outlet = models.ForeignKey(Outlet, on_delete=models.PROTECT, related_name="sales")
    date = models.DateField()
    description = models.CharField(max_length=300, blank=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2, help_text="Net of tax")
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    method = models.CharField(max_length=14, default="cash")
    journal = models.ForeignKey("accounting.JournalEntry", null=True, on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="uniq_outletsale_number"),
                       models.CheckConstraint(condition=Q(amount__gt=0), name="outletsale_positive")]


class FolioDiscount(OrgScopedModel):
    """A discount or allowance given to a guest. Reduces the folio and is posted through the 'hotel.discount' rule."""
    reservation = models.ForeignKey(Reservation, on_delete=models.PROTECT, related_name="discounts")
    date = models.DateField()
    reason = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=14, decimal_places=2)  # net of tax
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    journal = models.ForeignKey("accounting.JournalEntry", null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["date", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="discount_positive")]
