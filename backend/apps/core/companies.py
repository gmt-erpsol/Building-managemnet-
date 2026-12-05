"""Multi-company: the head-office administrator creates and manages the companies of the group.
The platform owner (Administrator) creates every company. Every company is a separate tenant: its own users, properties, buildings, books and documents. Nothing is shared between companies."""
from datetime import date

from django.db import transaction
from django.utils.text import slugify
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .exceptions import DomainError
from .models import MODULE_KEYS, Language, ModuleEntitlement, Organization, Role, User, record_audit


def is_platform_admin(u) -> bool:
    """Only the platform owner (the installation's super admin) creates and configures companies."""
    return bool(u.is_authenticated and u.is_superuser and u.is_active)


class IsPlatformAdmin(BasePermission):
    message = "Only the platform owner can manage companies."

    def has_permission(self, request, view):
        return is_platform_admin(request.user)


def _out(o: Organization):
    ents = {e.module: e.enabled for e in o.entitlements.all()}
    return {"id": o.id, "name": o.name, "slug": o.slug, "default_currency": o.default_currency, "default_language": o.default_language,
            "is_active": o.is_active, "is_demo": o.is_demo, "legal_name": o.legal_name, "tin": o.tin, "city": o.city, "phone": o.phone,
            "users": o.users.exclude(role__in=("tenant", "hotel_guest")).count(),
            "admins": [u.username for u in o.users.filter(role=Role.COMPANY_ADMIN, is_active=True).order_by("username")],
            "modules": [m for m in MODULE_KEYS if ents.get(m)]}


@transaction.atomic
def create_company(actor, name, slug, admin_username, admin_password, currency="ETB", language="en", modules=None, fy_start=None):
    from apps.accounting.seed import create_fiscal_year, seed_default_chart
    from apps.construction.seed import seed_default_cost_codes
    from .users_admin import _check_password
    name = (name or "").strip()
    if not name:
        raise DomainError("Enter the company name.")
    slug = slugify(slug or name)[:50]
    if not slug:
        raise DomainError("Enter a company code (letters and numbers).")
    if Organization.objects.filter(slug=slug).exists():
        raise DomainError(f"The company code '{slug}' is already used.")
    admin_username = (admin_username or "").strip()
    if not admin_username:
        raise DomainError("Enter a username for the company administrator.")
    if User.objects.filter(username__iexact=admin_username).exists():
        raise DomainError(f"Username '{admin_username}' is already used by another login (usernames are unique across all companies, capitals ignored). Try '{admin_username}.{slug}' or another name.")
    currency = (currency or "ETB").upper()
    if len(currency) != 3 or not currency.isalpha():
        raise DomainError("Currency must be a 3-letter code such as ETB or USD.")
    if language not in Language.values:
        raise DomainError("Unknown language.")
    mods = [m for m in (modules if modules is not None else MODULE_KEYS) if m in MODULE_KEYS]
    org = Organization.objects.create(name=name, slug=slug, default_currency=currency, default_language=language)
    _check_password(admin_password, org=org)
    for m in MODULE_KEYS:
        ModuleEntitlement.objects.create(organization=org, module=m, enabled=m in mods)
    u = User(username=admin_username, organization=org, role=Role.COMPANY_ADMIN)
    u.set_password(admin_password)
    u.save()
    seed_default_chart(org)
    seed_default_cost_codes(org)
    y = int(fy_start[:4]) if fy_start else date.today().year
    create_fiscal_year(org, date(y, 1, 1), f"FY{y}")
    record_audit(actor, "company.create", None, organization=org, company=name, slug=slug)
    return org


class CompaniesView(APIView):
    permission_classes = [IsAuthenticated, IsPlatformAdmin]

    def get(self, request):
        return Response([_out(o) for o in Organization.objects.prefetch_related("entitlements").order_by("name")])

    def post(self, request):
        d = request.data
        org = create_company(request.user, d.get("name"), d.get("slug"), d.get("admin_username"), d.get("admin_password", ""),
                             d.get("default_currency", "ETB"), d.get("default_language", "en"), d.get("modules"), d.get("fy_start"))
        return Response(_out(org), status=201)


class CompanyDetailView(APIView):
    permission_classes = [IsAuthenticated, IsPlatformAdmin]

    def patch(self, request, pk):
        org = Organization.objects.filter(pk=pk).first()
        if org is None:
            raise DomainError("Unknown company.")
        d = request.data
        with transaction.atomic():
            if "name" in d:
                if not (d["name"] or "").strip():
                    raise DomainError("The company name cannot be empty.")
                org.name = d["name"].strip()
            if "is_active" in d:
                if not isinstance(d["is_active"], bool):
                    raise DomainError("is_active must be true or false.")
                if not d["is_active"] and org.pk == request.user.organization_id:
                    raise DomainError("You cannot switch off the company you are signed in to.")
                org.is_active = d["is_active"]
            org.save()
            if "modules" in d:
                if not isinstance(d["modules"], list):
                    raise DomainError("modules must be a list.")
                for m in MODULE_KEYS:
                    ModuleEntitlement.objects.update_or_create(organization=org, module=m, defaults={"enabled": m in d["modules"]})
            record_audit(request.user, "company.update", None, organization=org, company=org.name, active=org.is_active)
        return Response(_out(Organization.objects.prefetch_related("entitlements").get(pk=org.pk)))
