from datetime import date

from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import PORTAL_ROLES, ModuleEntitlement, Role, RolePermission


def role_levels(user):
    """The company's permission overrides for this user's role: {module: 'none'|'read'|'write'} (empty = built-in defaults)."""
    key = user.custom_role.code if user.custom_role_id else user.role
    return {r.module: r.level for r in RolePermission.objects.filter(organization_id=user.organization_id, role_code=key)}


# ---------------------------------------------------------------------------------------------------------------
# Who may READ what. Reads are denied by default: a role can read a module only if it is listed here (or the company
# gave it an explicit permission under Roles & permissions, or switched on "Let every staff role read everything").
R = Role
_ALL_STAFF = {r for r in Role if r not in PORTAL_ROLES}
READ_DEFAULT = {
    "properties": _ALL_STAFF,                                       # buildings, floors, units: reference data used by every screen
    "maintenance": _ALL_STAFF,                                      # work orders can be raised and followed by anyone
    "hr": _ALL_STAFF,                                               # the HR views apply their own, stricter rule (HrReaders)
    "leasing": {R.MALL_MANAGER, R.PROPERTY_MANAGER, R.LEASING_OFFICER, R.ACCOUNTANT, R.FINANCE_MANAGER, R.CASHIER, R.MAINTENANCE_MANAGER, R.AUDITOR},
    "billing": {R.MALL_MANAGER, R.PROPERTY_MANAGER, R.LEASING_OFFICER, R.ACCOUNTANT, R.FINANCE_MANAGER, R.CASHIER, R.AUDITOR},
    "accounting": {R.MALL_MANAGER, R.ACCOUNTANT, R.FINANCE_MANAGER, R.CASHIER, R.AUDITOR, R.PROCUREMENT_OFFICER, R.STOREKEEPER,
                   R.CONSTRUCTION_MANAGER, R.PROJECT_MANAGER, R.HOTEL_MANAGER, R.RECEPTIONIST},    # chart of accounts etc. for forms; journals and reports are narrower (below)
    "construction": {R.MALL_MANAGER, R.PROPERTY_MANAGER, R.CONSTRUCTION_MANAGER, R.PROJECT_MANAGER, R.SITE_ENGINEER, R.PROCUREMENT_OFFICER,
                     R.STOREKEEPER, R.ACCOUNTANT, R.FINANCE_MANAGER, R.AUDITOR},
    "hotel": {R.HOTEL_MANAGER, R.RECEPTIONIST, R.RESERVATION_OFFICER, R.HOUSEKEEPING_SUPERVISOR, R.HOUSEKEEPING_STAFF, R.MALL_MANAGER,
              R.ACCOUNTANT, R.FINANCE_MANAGER, R.CASHIER, R.AUDITOR},
    "utilities": {R.MALL_MANAGER, R.PROPERTY_MANAGER, R.MAINTENANCE_MANAGER, R.MAINTENANCE_TECHNICIAN, R.LEASING_OFFICER, R.ACCOUNTANT, R.FINANCE_MANAGER, R.AUDITOR},
    "procurement": {R.PROCUREMENT_OFFICER, R.STOREKEEPER, R.FINANCE_MANAGER, R.ACCOUNTANT, R.AUDITOR, R.MALL_MANAGER, R.CONSTRUCTION_MANAGER,
                    R.PROJECT_MANAGER, R.SITE_ENGINEER, R.MAINTENANCE_MANAGER, R.HOTEL_MANAGER},
    "sms": {R.MALL_MANAGER, R.PROPERTY_MANAGER, R.LEASING_OFFICER, R.ACCOUNTANT, R.FINANCE_MANAGER, R.HOTEL_MANAGER, R.RECEPTIONIST, R.AUDITOR},
    "portals": {R.MALL_MANAGER, R.PROPERTY_MANAGER, R.LEASING_OFFICER, R.HOTEL_MANAGER, R.RECEPTIONIST, R.RESERVATION_OFFICER, R.ACCOUNTANT, R.FINANCE_MANAGER, R.CASHIER, R.AUDITOR},
}
# narrower lists for the most sensitive screens inside a module (a view sets `read_roles` to one of these)
FINANCE_READ = {R.MALL_MANAGER, R.ACCOUNTANT, R.FINANCE_MANAGER, R.AUDITOR}                      # journals, statements, ledgers, posting rules
PAYABLES_READ = {R.PROCUREMENT_OFFICER, R.MALL_MANAGER, R.ACCOUNTANT, R.FINANCE_MANAGER, R.AUDITOR}   # supplier bills, advances, withholding, procurement reports


def open_read(user):
    """Company switch (System Administration -> Settings -> Security): every staff role may read everything, as in the earliest versions."""
    from .settings_store import get_setting
    org = user.organization
    return bool(org and get_setting(org, "security.open_read_access"))


def can_read(user, module, read_roles=None, levels=None):
    """May this staff user read `module` (optionally a narrower screen with its own role list)? Used by the permission class,
    the dashboard, notifications, exports and the sign-in profile, so they can never disagree."""
    if not module or user.is_superuser or user.role == Role.COMPANY_ADMIN:
        return True
    levels = role_levels(user) if levels is None else levels
    lv = levels.get(module)
    if lv == "none":
        return False
    if lv in ("read", "write"):
        return True
    if open_read(user):
        return True
    allowed = read_roles if read_roles is not None else READ_DEFAULT.get(module, set())
    return user.role in allowed


class ModuleLicensed(BasePermission):
    """Server-side module licensing: a view with `module_key` is blocked unless the
    user's organization has an active, unexpired entitlement. Cannot be bypassed from the UI."""
    message = "This module is not licensed for your organization."

    def has_permission(self, request, view):
        key = getattr(view, "module_key", None)
        user = request.user
        if key is None or not user.is_authenticated:
            return True
        if user.is_superuser and user.organization_id is None:
            return True
        org = user.organization
        if org is None or not org.is_active:
            return False
        ent = ModuleEntitlement.objects.filter(organization=org, module=key, enabled=True).first()
        return bool(ent and (ent.valid_until is None or ent.valid_until >= date.today()))


class OrgRolePermission(BasePermission):
    """Staff only (portal roles are excluded). Reads: only the roles meant for the module (READ_DEFAULT / view.read_roles) unless the
    company set its own permission or opened reading to everybody. Writes: company admin, or roles listed in view.write_roles."""

    def has_permission(self, request, view):
        u = request.user
        if not u.is_authenticated:
            return False
        if u.is_superuser:
            return True
        if u.organization_id is None or u.role in PORTAL_ROLES:
            return False
        if u.role != Role.COMPANY_ADMIN:
            module = getattr(view, "module_key", None)
            if module:
                cache = getattr(request, "_tv_levels", None)
                if cache is None:
                    cache = request._tv_levels = role_levels(u)
                level = cache.get(module)
                if level == "none":
                    return False
                if level == "read":
                    return request.method in SAFE_METHODS
                if level == "write":
                    return True
        if request.method in SAFE_METHODS:
            module = getattr(view, "module_key", None)
            if u.role == Role.COMPANY_ADMIN or not module:
                return True
            cache = getattr(request, "_tv_levels", None)
            if cache is None:
                cache = request._tv_levels = role_levels(u)
            return can_read(u, module, getattr(view, "read_roles", None), cache)
        if u.role == Role.COMPANY_ADMIN:
            return True
        action_roles = getattr(view, "action_roles", {}).get(getattr(view, "action", None))
        allowed = action_roles if action_roles is not None else getattr(view, "write_roles", ())
        return u.role in allowed
