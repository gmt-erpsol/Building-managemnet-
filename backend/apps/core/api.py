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

    def to_internal_value(self, data):
        from .options import check_open_fields
        out = super().to_internal_value(data)
        check_open_fields(self, out)
        return out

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

    def finalize_response(self, request, response, *args, **kwargs):
        """Every record this API returns carries the company it belongs to (company, company_name), so each document
        and register shows whose it is. Lists are always scoped to the caller's own company."""
        response = super().finalize_response(request, response, *args, **kwargs)
        u = getattr(request, "user", None)
        data = getattr(response, "data", None)
        if u is not None and u.is_authenticated and u.organization_id and 200 <= response.status_code < 300 and isinstance(data, (dict, list)):
            name, oid = u.organization.name, u.organization_id
            stamp = lambda d: d.update(company=oid, company_name=name) if isinstance(d, dict) and "id" in d else None
            if isinstance(data, dict) and isinstance(data.get("results"), list):
                for it in data["results"]:
                    stamp(it)
            elif isinstance(data, list):
                for it in data:
                    stamp(it)
            else:
                stamp(data)
        return response

    def perform_create(self, serializer):
        obj = serializer.save(organization=self.request.user.organization)
        record_audit(self.request.user, "create", obj)

    def perform_update(self, serializer):
        obj = serializer.save()
        record_audit(self.request.user, "update", obj)

    def perform_destroy(self, instance):
        record_audit(self.request.user, "delete", instance)
        instance.delete()
