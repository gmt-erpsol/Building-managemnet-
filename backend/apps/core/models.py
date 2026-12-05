from django.contrib.auth.models import AbstractUser
from django.db import models

# Licensable modules. Disabled modules are blocked at the API (see permissions.ModuleLicensed).
MODULE_KEYS = [
    "properties", "leasing", "billing", "accounting", "construction", "hotel",
    "utilities", "maintenance", "procurement", "sms", "portals", "hr",
]
MODULE_CHOICES = [(m, m.replace("_", " ").title()) for m in MODULE_KEYS]


class Language(models.TextChoices):
    EN = "en", "English"
    AM = "am", "አማርኛ"
    OM = "om", "Afaan Oromoo"
    TI = "ti", "ትግርኛ"
    SO = "so", "Soomaali"


class Role(models.TextChoices):
    COMPANY_ADMIN = "company_admin", "Company Administrator"
    MALL_MANAGER = "mall_manager", "Mall Manager"
    PROPERTY_MANAGER = "property_manager", "Property Manager"
    LEASING_OFFICER = "leasing_officer", "Leasing Officer"
    ACCOUNTANT = "accountant", "Accountant"
    FINANCE_MANAGER = "finance_manager", "Finance Manager"
    CASHIER = "cashier", "Cashier"
    CONSTRUCTION_MANAGER = "construction_manager", "Construction Manager"
    PROJECT_MANAGER = "project_manager", "Project Manager"
    SITE_ENGINEER = "site_engineer", "Site Engineer"
    PROCUREMENT_OFFICER = "procurement_officer", "Procurement Officer"
    STOREKEEPER = "storekeeper", "Storekeeper"
    HOTEL_MANAGER = "hotel_manager", "Hotel Manager"
    RECEPTIONIST = "receptionist", "Receptionist"
    RESERVATION_OFFICER = "reservation_officer", "Reservation Officer"
    HOUSEKEEPING_SUPERVISOR = "housekeeping_supervisor", "Housekeeping Supervisor"
    HOUSEKEEPING_STAFF = "housekeeping_staff", "Housekeeping Staff"
    MAINTENANCE_MANAGER = "maintenance_manager", "Maintenance Manager"
    MAINTENANCE_TECHNICIAN = "maintenance_technician", "Maintenance Technician"
    HR_MANAGER = "hr_manager", "HR Manager"
    AUDITOR = "auditor", "Auditor"
    TENANT = "tenant", "Tenant (portal)"
    HOTEL_GUEST = "hotel_guest", "Hotel Guest (portal)"


PORTAL_ROLES = {Role.TENANT, Role.HOTEL_GUEST}


class Organization(models.Model):
    """A customer organization (platform-level tenant)."""
    name = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    default_language = models.CharField(max_length=5, choices=Language.choices, default=Language.EN)
    default_currency = models.CharField(max_length=3, default="ETB")
    is_active = models.BooleanField(default=True)
    # company profile (System Administration -> Company)
    legal_name = models.CharField(max_length=200, blank=True)
    tin = models.CharField("TIN", max_length=30, blank=True)
    vat_number = models.CharField(max_length=30, blank=True)
    registration_no = models.CharField("Trade licence / registration no.", max_length=60, blank=True)
    address = models.CharField(max_length=250, blank=True)
    city = models.CharField(max_length=80, blank=True)
    country = models.CharField(max_length=80, blank=True, default="Ethiopia")
    phone = models.CharField(max_length=40, blank=True)
    email = models.CharField(max_length=120, blank=True)
    website = models.CharField(max_length=160, blank=True)
    # True while the company holds generated DEMO data (System Administration -> Demo data). Only then may it be cleared in the app.
    is_demo = models.BooleanField(default=False)
    logo = models.TextField(blank=True, default="")      # the company logo as a small image data URL (png / jpeg / webp / gif); shown beside the company name
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class ModuleEntitlement(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="entitlements")
    module = models.CharField(max_length=40, choices=MODULE_CHOICES)
    enabled = models.BooleanField(default=True)
    valid_until = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "module"], name="uniq_org_module")]


class User(AbstractUser):
    class Theme(models.TextChoices):
        BLUE_DARK = "blue_dark", "Blue Dark"
        WHITE_LIGHT = "white_light", "White Light"
        SYSTEM = "system", "Follow System"

    organization = models.ForeignKey(Organization, null=True, blank=True, on_delete=models.PROTECT,
                                     related_name="users")
    role = models.CharField(max_length=40, choices=Role.choices, default=Role.AUDITOR)
    language = models.CharField(max_length=5, choices=Language.choices, blank=True)
    theme = models.CharField(max_length=20, choices=Theme.choices, default=Theme.BLUE_DARK)
    # optional company-defined role: the built-in `role` stays as its base; permissions of the custom role override it
    custom_role = models.ForeignKey("core.CustomRole", null=True, blank=True, on_delete=models.SET_NULL, related_name="users")
    # head-office login that may create and manage the other companies of the group (System Administration -> Companies)
    can_manage_companies = models.BooleanField(default=False)   # legacy flag: no longer grants anything, only the platform owner (is_superuser) manages companies

    # --- platform owner "acting inside a company" -------------------------------------------------------------
    # The platform owner (is_superuser, no company of its own) may open any company by sending the X-Company header
    # (see auth.PlatformJWTAuthentication). For that request only, the in-memory user carries that company and the
    # administrator role. save() always writes the real values back, so this can never be stored on the user.
    def act_in(self, org):
        self._real = (self.organization_id, self.role)
        self.organization = org
        self.role = Role.COMPANY_ADMIN
        self.acting_company = True

    acting_company = False
    impersonator = None            # set for one request when a token carries the real person behind an impersonation
    _real = None

    @property
    def is_platform_owner(self):
        return bool(self.is_superuser and self.is_active)

    def save(self, *args, **kwargs):
        if self._real is None:
            return super().save(*args, **kwargs)
        shown = (self.organization_id, self.role)
        self.organization_id, self.role = self._real
        try:
            return super().save(*args, **kwargs)
        finally:
            self.organization_id, self.role = shown


class OrgScopedModel(models.Model):
    """Base for every business record owned by a customer organization."""
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="+")

    class Meta:
        abstract = True


class CustomOption(OrgScopedModel):
    """A choice a company added itself to a pick-list (unit type, billing frequency ...): the "Add new" entry of a drop-down.
    `value` is what is stored on records, `label` what people read. For billing frequency `months` says how long one period is."""
    group = models.CharField(max_length=40)
    value = models.CharField(max_length=40)
    label = models.CharField(max_length=120)
    months = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "group", "value"], name="uniq_custom_option")]
        ordering = ["label"]


class AuditLog(models.Model):
    """Append-only record of significant actions."""
    organization = models.ForeignKey(Organization, null=True, on_delete=models.SET_NULL, related_name="+")
    user = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=60)
    model = models.CharField(max_length=80, blank=True)
    object_id = models.CharField(max_length=40, blank=True)
    detail = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["organization", "created_at"])]

    def save(self, *args, **kwargs):
        if self.pk:
            raise PermissionError("Audit log entries are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Audit log entries cannot be deleted.")


def record_audit(user, action, obj=None, organization=None, **detail):
    imp = getattr(user, "impersonator", None)          # work done while someone else is impersonating this user is marked as such
    if imp is not None and "impersonated_by" not in detail:
        detail["impersonated_by"] = imp.username
    org = organization or getattr(obj, "organization", None) or getattr(user, "organization", None)
    return AuditLog.objects.create(
        organization=org, user=user if getattr(user, "pk", None) else None, action=action,
        model=obj.__class__.__name__ if obj is not None else "",
        object_id=str(getattr(obj, "pk", "") or ""), detail=detail,
    )


# ---------------------------------------------------------------- system administration
PERMISSION_LEVELS = [("none", "No access"), ("read", "View only"), ("write", "View and change")]


class CustomRole(models.Model):
    """A role the company designs itself. It starts from a built-in base role and can then be given its own permission levels."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="custom_roles")
    code = models.SlugField(max_length=40)
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=300, blank=True)
    base_role = models.CharField(max_length=40, choices=Role.choices)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_org_custom_role")]


class RolePermission(models.Model):
    """Per-company override of what a role may do in a module. No row = the built-in default behaviour applies."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="role_permissions")
    role_code = models.CharField(max_length=60)
    module = models.CharField(max_length=40, choices=MODULE_CHOICES)
    level = models.CharField(max_length=10, choices=PERMISSION_LEVELS)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "role_code", "module"], name="uniq_role_module")]


class ApprovalPolicy(models.Model):
    """Workflow rule: an action of this kind at or above `min_amount` must be approved by `approver_role` first."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="approval_policies")
    name = models.CharField(max_length=120)
    event = models.CharField(max_length=40)
    min_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    approver_role = models.CharField(max_length=60)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class ApprovalCase(models.Model):
    """A company's own kind of case that needs approval (the built-in cases live in approvals.EVENTS). A custom case is not checked automatically by the
    application: staff open a request for it (Approvals -> New request), the chosen approver decides, and the request is the record."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="approval_cases")
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=120)
    module = models.CharField(max_length=30, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_approvalcase_code")]
        ordering = ["name"]


class ApprovalRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Waiting"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        USED = "used", "Used"
        CANCELLED = "cancelled", "Cancelled"

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="approval_requests")
    policy = models.ForeignKey(ApprovalPolicy, null=True, on_delete=models.SET_NULL, related_name="requests")
    event = models.CharField(max_length=40)
    subject = models.CharField(max_length=80)
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    summary = models.CharField(max_length=300, blank=True)
    approver_role = models.CharField(max_length=60)
    requested_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    decided_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["organization", "status"])]


class SystemSetting(models.Model):
    """Company-level configuration values (branding, footer, security, interface). Allowed keys live in sysadmin.SETTINGS."""
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="system_settings")
    key = models.CharField(max_length=60)
    value = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="uniq_org_setting")]


class PlatformSetting(models.Model):
    """Platform-wide configuration owned by the platform owner (not by any company), e.g. the look of the whole application."""
    key = models.CharField(max_length=60, unique=True)
    value = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")


def _attachment_path(instance, filename):
    import uuid
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    return f"attachments/org{instance.organization_id}/{uuid.uuid4().hex}.{ext}"


class Attachment(OrgScopedModel):
    """A document attached to any business record (tenant, lease, unit, supplier, project...). `target` is 'app.Model', `object_id` its id."""
    target = models.CharField(max_length=60, db_index=True)
    object_id = models.PositiveIntegerField(db_index=True)
    title = models.CharField(max_length=200)
    category = models.CharField(max_length=60, blank=True)
    file = models.FileField(upload_to=_attachment_path)
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100, blank=True)
    size = models.PositiveIntegerField(default=0)
    uploaded_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["organization", "target", "object_id"])]
