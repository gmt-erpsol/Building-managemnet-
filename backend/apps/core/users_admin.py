"""User administration for the company administrator: create staff logins, assign roles, activate/deactivate, reset passwords.
Portal logins (tenants / hotel guests) are managed under Portal Logins, never here."""
from django.db import transaction
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.routers import SimpleRouter

from .exceptions import DomainError
from .companies import is_platform_admin
from .models import PORTAL_ROLES, CustomRole, Language, Organization, Role, User, record_audit
from .settings_store import get_setting

STAFF_ROLES = [(r.value, r.label) for r in Role if r not in PORTAL_ROLES]
STAFF_VALUES = {v for v, _ in STAFF_ROLES}


class IsCompanyAdmin(BasePermission):
    message = "Only the company administrator can manage users."

    def has_permission(self, request, view):
        u = request.user
        return bool(u.is_authenticated and u.organization_id and u.role == Role.COMPANY_ADMIN)


class IsCompanyAdminOrOwner(BasePermission):
    """User administration: a company administrator (own company) or the platform owner (every company)."""
    message = "Only the company administrator or the platform owner can manage users."

    def has_permission(self, request, view):
        u = request.user
        return bool(u.is_authenticated and (is_platform_admin(u) or (u.organization_id and u.role == Role.COMPANY_ADMIN)))


def _check_password(pw, user=None, org=None):
    """Passwords have no length or character rules: the only requirement is that one is entered."""
    if not isinstance(pw, str) or pw == "":
        raise DomainError("Enter a password.")


def _admins_left(org, excluding=None):
    qs = User.objects.filter(organization=org, role=Role.COMPANY_ADMIN, is_active=True)
    return qs.exclude(pk=excluding.pk).count() if excluding else qs.count()


@transaction.atomic
def _custom(org, code):
    cr = CustomRole.objects.filter(organization=org, pk=code, is_active=True).first() if code not in (None, "", 0) else None
    if code not in (None, "", 0) and cr is None:
        raise DomainError("Unknown or switched-off custom role.")
    return cr


def create_user(org, actor, username, password, role, first_name="", last_name="", email="", language="", custom_role=None):
    username = (username or "").strip()
    if not username:
        raise DomainError("Username is required.")
    cr = _custom(org, custom_role)
    if cr:
        role = cr.base_role
    if role not in STAFF_VALUES:
        raise DomainError("Choose a staff role. Tenant and guest logins are created under Portal Logins.")
    if User.objects.filter(username__iexact=username).exists():
        raise DomainError(f"Username '{username}' is already used by another login (usernames are unique across all companies, capitals ignored). Try '{username}.{org.slug}' or another name.")
    if language and language not in Language.values:
        raise DomainError("Unknown language.")
    _check_password(password, org=org)
    u = User(username=username, organization=org, role=role, custom_role=cr, first_name=first_name, last_name=last_name, email=email, language=language or "")
    u.set_password(password)
    u.save()
    record_audit(actor, "user.create", u, role=role)
    return u


@transaction.atomic
def update_user(target, actor, **data):
    if "custom_role" in data:
        if target.pk == actor.pk:
            raise DomainError("You cannot change your own role.")
        cr = _custom(target.organization, data.pop("custom_role"))
        if cr:
            data["role"] = cr.base_role
        target.custom_role = cr
    elif "role" in data and data["role"] != target.role:
        target.custom_role = None            # choosing a built-in role clears any custom role
    if "role" in data and data["role"] != target.role:
        if data["role"] not in STAFF_VALUES:
            raise DomainError("Choose a staff role.")
        if target.pk == actor.pk:
            raise DomainError("You cannot change your own role.")
        if target.role == Role.COMPANY_ADMIN and _admins_left(target.organization, excluding=target) == 0:
            raise DomainError("At least one active company administrator must remain.")
    if "is_active" in data and data["is_active"] is False and target.is_active:
        if target.pk == actor.pk:
            raise DomainError("You cannot deactivate your own login.")
        if target.role == Role.COMPANY_ADMIN and _admins_left(target.organization, excluding=target) == 0:
            raise DomainError("At least one active company administrator must remain.")
    if data.get("language") not in (None, "", *Language.values):
        raise DomainError("Unknown language.")
    for k in ("first_name", "last_name", "email", "role", "is_active", "language"):
        if k in data:
            setattr(target, k, data[k])
    target.save()
    record_audit(actor, "user.update", target, role=target.role, active=target.is_active)
    return target


def set_user_password(target, actor, password):
    _check_password(password, target, target.organization)
    target.set_password(password)
    target.save(update_fields=["password"])
    record_audit(actor, "user.password_reset", target)


class UserSerializer(serializers.ModelSerializer):
    role_label = serializers.SerializerMethodField()
    custom_role_name = serializers.CharField(source="custom_role.name", read_only=True, default=None)
    company_name = serializers.CharField(source="organization.name", read_only=True, default="")

    class Meta:
        model = User
        fields = ["id", "company", "company_name", "username", "first_name", "last_name", "email", "role", "role_label", "custom_role", "custom_role_name", "language", "is_active", "last_login", "date_joined"]
        read_only_fields = fields

    company = serializers.IntegerField(source="organization_id", read_only=True)

    def get_role_label(self, u):
        if u.custom_role_id:
            return u.custom_role.name
        return Role(u.role).label if u.role in Role.values else u.role


class UserAdminViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated, IsCompanyAdminOrOwner]
    search_fields = ["username", "first_name", "last_name", "email"]
    filterset_fields = ["role", "is_active"]

    def get_queryset(self):
        u = self.request.user
        qs = User.objects.exclude(role__in=PORTAL_ROLES).exclude(is_superuser=True).select_related("organization", "custom_role").order_by("organization__name", "username")
        if is_platform_admin(u):                                 # the platform owner sees every company, or one chosen with ?company=
            cid = self.request.query_params.get("company")
            return qs.filter(organization_id=cid) if cid and cid.isdigit() else qs
        return qs.filter(organization_id=u.organization_id)

    def create(self, request):
        d = request.data
        org = request.user.organization
        if org is None and d.get("company") in (None, ""):
            raise DomainError("Choose the company this user belongs to.")
        if d.get("company") not in (None, "", request.user.organization_id):
            if not is_platform_admin(request.user):
                raise DomainError("You can only create users for your own company.")
            org = Organization.objects.filter(pk=d.get("company"), is_active=True).first()
            if org is None:
                raise DomainError("Unknown or switched-off company.")
        u = create_user(org, request.user, d.get("username"), d.get("password", ""), d.get("role"),
                        d.get("first_name", ""), d.get("last_name", ""), d.get("email", ""), d.get("language", ""), d.get("custom_role"))
        return Response(UserSerializer(u).data, status=201)

    def partial_update(self, request, pk=None):
        data = {k: v for k, v in request.data.items() if k in ("first_name", "last_name", "email", "role", "custom_role", "is_active", "language")}
        if "is_active" in data and not isinstance(data["is_active"], bool):
            raise DomainError("is_active must be true or false.")
        return Response(UserSerializer(update_user(self.get_object(), request.user, **data)).data)

    update = partial_update

    @action(detail=True, methods=["post"], url_path="set-password")
    def set_password(self, request, pk=None):
        set_user_password(self.get_object(), request.user, request.data.get("password", ""))
        return Response({"ok": True})

    @action(detail=True, methods=["post"])
    def impersonate(self, request, pk=None):
        from . import impersonation
        return Response(impersonation.start(request.user, self.get_object()))

    @action(detail=False, methods=["get"])
    def roles(self, request):
        return Response([{"value": v, "label": l} for v, l in STAFF_ROLES])


router = SimpleRouter()
router.register("users", UserAdminViewSet)
