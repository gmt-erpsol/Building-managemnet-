from rest_framework import serializers

from .models import User


class MeSerializer(serializers.ModelSerializer):
    organization_name = serializers.CharField(source="organization.name", read_only=True, default=None)
    organization_is_demo = serializers.BooleanField(source="organization.is_demo", read_only=True, default=False)
    modules = serializers.SerializerMethodField()
    settings = serializers.SerializerMethodField()
    access = serializers.SerializerMethodField()
    custom_role_name = serializers.CharField(source="custom_role.name", read_only=True, default=None)

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name", "role", "language", "theme",
                  "organization", "organization_name", "organization_is_demo", "modules", "settings", "access", "custom_role_name", "can_manage_companies"]
        read_only_fields = ["id", "username", "role", "organization", "organization_name", "organization_is_demo", "modules", "settings", "access", "custom_role_name", "can_manage_companies"]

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
