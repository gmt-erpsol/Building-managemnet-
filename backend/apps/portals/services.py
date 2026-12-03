from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.core.exceptions import DomainError
from apps.core.models import Role, User, record_audit

from .models import PortalAccount


@transaction.atomic
def create_account(org, username, password, tenant=None, guest=None, staff=None) -> PortalAccount:
    if (tenant is None) == (guest is None):
        raise DomainError("Choose either a tenant or a guest.")
    subject = tenant or guest
    if subject.organization_id != org.id:
        raise DomainError("Invalid tenant or guest.")
    if not username or User.objects.filter(username=username).exists():
        raise DomainError("That username is not available.")
    if not isinstance(password, str) or password == "":
        raise DomainError("Enter a password.")
    u = User.objects.create_user(username=username, password=password, organization=org,
                                 role=Role.TENANT if tenant else Role.HOTEL_GUEST)
    acct = PortalAccount.objects.create(organization=org, user=u, tenant=tenant, guest=guest)
    record_audit(staff, "portal.create", acct, username=username)
    return acct


@transaction.atomic
def set_active(acct, active, staff=None):
    acct.user.is_active = active
    acct.user.save(update_fields=["is_active"])
    record_audit(staff, "portal.activate" if active else "portal.deactivate", acct)
    return acct


@transaction.atomic
def reset_password(acct, password, staff=None):
    """Staff set a new password for a tenant or guest login (also for demo / existing logins)."""
    from apps.core.users_admin import set_user_password
    set_user_password(acct.user, staff, password)
    record_audit(staff, "portal.password_reset", acct)
    return acct


@transaction.atomic
def delete_account(acct, staff=None):
    """Remove a tenant/guest login completely. The tenant or guest record itself is not touched."""
    user, name = acct.user, acct.user.username
    record_audit(staff, "portal.delete", acct, username=name)
    acct.delete()
    user.delete()
