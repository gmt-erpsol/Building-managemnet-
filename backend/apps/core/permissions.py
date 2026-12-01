from datetime import date

from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import PORTAL_ROLES, ModuleEntitlement, Role, RolePermission


def role_levels(user):
    """The company's permission overrides for this user's role: {module: 'none'|'read'|'write'} (empty = built-in defaults)."""
    key = user.custom_role.code if user.custom_role_id else user.role
    return {r.module: r.level for r in RolePermission.objects.filter(organization_id=user.organization_id, role_code=key)}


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
    """Staff only (portal roles are excluded). Reads: any staff role.
    Writes: company admin, or roles listed in view.write_roles."""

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
            return True
        if u.role == Role.COMPANY_ADMIN:
            return True
        action_roles = getattr(view, "action_roles", {}).get(getattr(view, "action", None))
        allowed = action_roles if action_roles is not None else getattr(view, "write_roles", ())
        return u.role in allowed
