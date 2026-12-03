from django.db import models

from apps.core.models import OrgScopedModel, User


class Usage(models.TextChoices):
    RETAIL = "retail", "Retail"
    OFFICE = "office", "Offices"
    HOTEL = "hotel", "Hotel"
    RESTAURANT = "restaurant", "Restaurants / food court"
    PARKING = "parking", "Parking"
    WAREHOUSE = "warehouse", "Warehouse"
    COMMON = "common", "Common areas"
    MIXED = "mixed", "Mixed"
    FUTURE = "future", "Future construction"


class Property(OrgScopedModel):
    class Kind(models.TextChoices):
        MALL = "mall", "Shopping mall"
        COMMERCIAL = "commercial", "Commercial building"
        HOTEL = "hotel", "Hotel"
        MIXED = "mixed", "Mixed-use"
        OTHER = "other", "Other"

    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=20, default=Kind.MALL)   # open pick-list
    address = models.CharField(max_length=300, blank=True)
    city = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name_plural = "properties"
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_property_code")]

    def __str__(self):
        return self.name


class Building(OrgScopedModel):
    property = models.ForeignKey(Property, on_delete=models.PROTECT, related_name="buildings")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=200)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["property", "code"], name="uniq_building_code")]

    def save(self, *a, **k):
        self.organization_id = self.property.organization_id  # always derived from parent
        super().save(*a, **k)

    def __str__(self):
        return self.name


class Floor(OrgScopedModel):
    class Status(models.TextChoices):
        OPERATIONAL = "operational", "Operational"
        PLANNED = "planned", "Planned"
        UNDER_CONSTRUCTION = "under_construction", "Under construction"
        CLOSED = "closed", "Closed"

    building = models.ForeignKey(Building, on_delete=models.PROTECT, related_name="floors")
    level = models.IntegerField(help_text="0 = ground, negative = basement")
    name = models.CharField(max_length=100, blank=True)
    intended_usage = models.CharField(max_length=20, choices=Usage.choices, default=Usage.RETAIL)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPERATIONAL)
    gross_area_sqm = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["building_id", "level"]
        constraints = [models.UniqueConstraint(fields=["building", "level"], name="uniq_floor_level")]

    def save(self, *a, **k):
        self.organization_id = self.building.organization_id
        super().save(*a, **k)

    def __str__(self):
        return f"{self.building} / {self.name or self.level}"


class FloorReclassification(OrgScopedModel):
    """Audit trail of controlled changes to a floor's intended usage."""
    floor = models.ForeignKey(Floor, on_delete=models.PROTECT, related_name="reclassifications")
    from_usage = models.CharField(max_length=20)
    to_usage = models.CharField(max_length=20)
    reason = models.TextField()
    changed_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class Zone(OrgScopedModel):
    floor = models.ForeignKey(Floor, on_delete=models.PROTECT, related_name="zones")
    name = models.CharField(max_length=100)
    usage = models.CharField(max_length=20, choices=Usage.choices, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["floor", "name"], name="uniq_zone_name")]

    def save(self, *a, **k):
        self.organization_id = self.floor.organization_id
        super().save(*a, **k)


class Unit(OrgScopedModel):
    class UnitType(models.TextChoices):
        SHOP = "shop", "Retail shop"
        OFFICE = "office", "Office"
        KIOSK = "kiosk", "Kiosk"
        RESTAURANT = "restaurant", "Restaurant"
        FOOD_COURT = "food_court", "Food court stall"
        WAREHOUSE = "warehouse", "Warehouse"
        HOTEL_ROOM = "hotel_room", "Hotel room"
        CONFERENCE = "conference", "Conference hall"
        PARKING = "parking", "Parking space"
        STORAGE = "storage", "Storage"
        COMMON = "common", "Common area"

    class Status(models.TextChoices):
        AVAILABLE = "available", "Available"
        RESERVED = "reserved", "Reserved"
        NEGOTIATION = "under_negotiation", "Under negotiation"
        OCCUPIED = "occupied", "Occupied"
        UNDER_CONSTRUCTION = "under_construction", "Under construction"
        UNDER_RENOVATION = "under_renovation", "Under renovation"
        UNDER_MAINTENANCE = "under_maintenance", "Under maintenance"
        UNAVAILABLE = "unavailable", "Temporarily unavailable"
        CLOSED = "closed", "Closed"

    floor = models.ForeignKey(Floor, on_delete=models.PROTECT, related_name="units")
    zone = models.ForeignKey(Zone, null=True, blank=True, on_delete=models.SET_NULL, related_name="units")
    code = models.CharField(max_length=30)
    unit_type = models.CharField(max_length=20, default=UnitType.SHOP)   # open pick-list: built-in or added by the company (core/options.py)
    area_sqm = models.DecimalField(max_digits=10, decimal_places=2)
    length_m = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    width_m = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    base_rate_per_sqm = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.AVAILABLE)

    # statuses that mean a tenant/operation depends on the unit
    COMMITTED = ("reserved", "under_negotiation", "occupied")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["floor", "code"], name="uniq_unit_code"),
            models.CheckConstraint(condition=models.Q(area_sqm__gt=0), name="unit_area_positive"),
        ]
        indexes = [models.Index(fields=["organization", "status"])]

    def save(self, *a, **k):
        self.organization_id = self.floor.organization_id
        super().save(*a, **k)

    def __str__(self):
        return f"{self.floor.building.code}-{self.code}"
