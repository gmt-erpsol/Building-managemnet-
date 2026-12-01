"""Shared API base classes enforcing organization isolation."""
from rest_framework import serializers, viewsets
from rest_framework.permissions import IsAuthenticated

from .models import record_audit
from .permissions import ModuleLicensed, OrgRolePermission


class OrgModelSerializer(serializers.ModelSerializer):
    """Rejects any related object that belongs to another organization,
    so a client can never link records across customers."""

    def get_unique_together_validators(self):
        return []  # organization is server-set; DB constraints + IntegrityError handler cover this

    def get_fields(self):
        fields = super().get_fields()
        f = fields.get("property")
        if f is not None and not f.read_only:  # the company is the top of the hierarchy; the internal site record is filled in automatically
            f.required = False
            f.allow_null = True
        return fields

    def validate(self, attrs):
        org_id = self.context["request"].user.organization_id
        if self.instance is None and "property" in self.fields and attrs.get("property") is None and org_id:
            from apps.properties.services import company_site
            attrs["property"] = company_site(self.context["request"].user.organization)
        for name, value in attrs.items():
            oid = getattr(value, "organization_id", None)
            if oid is not None and oid != org_id:
                raise serializers.ValidationError({name: "Invalid reference."})
        return super().validate(attrs)


class OrgScopedViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = None
    write_roles = ()

    def get_queryset(self):
        qs = super().get_queryset()
        org_id = self.request.user.organization_id
        return qs.filter(organization_id=org_id) if org_id else qs.none()

    def perform_create(self, serializer):
        obj = serializer.save(organization=self.request.user.organization)
        record_audit(self.request.user, "create", obj)

    def perform_update(self, serializer):
        obj = serializer.save()
        record_audit(self.request.user, "update", obj)

    def perform_destroy(self, instance):
        record_audit(self.request.user, "delete", instance)
        instance.delete()
