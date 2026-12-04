from rest_framework import serializers

from .models import User


class MeSerializer(serializers.ModelSerializer):
    organization_name = serializers.CharField(source="organization.name", read_only=True, default=None)
    organization_is_demo = serializers.BooleanField(source="organization.is_demo", read_only=True, default=False)
    organization_logo = serializers.CharField(source="organization.logo", read_only=True, default="")
    modules = serializers.SerializerMethodField()
    settings = serializers.SerializerMethodField()
    access = serializers.SerializerMethodField()
    custom_role_name = serializers.CharField(source="custom_role.name", read_only=True, default=None)
    is_platform_owner = serializers.BooleanField(read_only=True)
    acting_company = serializers.BooleanField(read_only=True)
    default_password = serializers.SerializerMethodField()
    no_read = serializers.SerializerMethodField()
    finance_read = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name", "role", "language", "theme",
                  "organization", "organization_name", "organization_logo", "organization_is_demo", "modules", "settings", "access", "custom_role_name", "can_manage_companies", "is_platform_owner", "acting_company", "default_password", "no_read", "finance_read", "impersonator", "can_impersonate"]
        read_only_fields = ["id", "username", "role", "organization", "organization_name", "organization_logo", "organization_is_demo", "modules", "settings", "access", "custom_role_name", "can_manage_companies", "is_platform_owner", "acting_company", "default_password", "no_read", "finance_read", "impersonator", "can_impersonate"]

    impersonator = serializers.SerializerMethodField()
    can_impersonate = serializers.SerializerMethodField()

    def get_impersonator(self, user):
        real = getattr(user, "impersonator", None)
        return {"id": real.pk, "username": real.username, "name": f"{real.first_name} {real.last_name}".strip()} if real else None

    def get_can_impersonate(self, user):
        from .impersonation import may_use
        return may_use(user)

    def get_default_password(self, user):
        """True while the platform owner still uses the installation password: the application keeps warning until it is changed."""
        from .platform import OWNER_DEFAULT_PASSWORD
        return bool(user.is_superuser and user.check_password(OWNER_DEFAULT_PASSWORD))

    def get_no_read(self, user):
        """Modules this person may not read by default (the menu hides them)."""
        from .models import MODULE_KEYS, Role
        from .permissions import can_read, role_levels
        if not user.organization_id or user.is_superuser or user.role == Role.COMPANY_ADMIN:
            return []
        lv = role_levels(user)
        return [m for m in MODULE_KEYS if not can_read(user, m, None, lv)]

    def get_finance_read(self, user):
        """May this person open journals, statements and other finance reports?"""
        from .models import Role
        from .permissions import FINANCE_READ, can_read
        if not user.organization_id or user.is_superuser or user.role == Role.COMPANY_ADMIN:
            return True
        return can_read(user, "accounting", FINANCE_READ)

    def get_modules(self, user):
        if not user.organization_id:
            return []
        from datetime import date
        return [e.module for e in user.organization.entitlements.filter(enabled=True)
                if e.valid_until is None or e.valid_until >= date.today()]

    def get_settings(self, user):
        if not user.organization_id:
            return {}
        from .settings_store import all_settings
        return all_settings(user.organization, public_only=True)

    def get_access(self, user):
        """Permission overrides for this user's role: {module: 'none'|'read'|'write'}; modules not listed use the built-in behaviour."""
        from .models import Role
        if not user.organization_id or user.role == Role.COMPANY_ADMIN:
            return {}
        from .permissions import role_levels
        return role_levels(user)
