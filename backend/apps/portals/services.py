from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.core.exceptions import DomainError
from apps.core.models import Role, User, record_audit

from .models import PortalAccount

_CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"           # no 0/O, 1/I/L: easy to read off a printed slip
_PW_CHARS = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _pick(chars, n):
    import secrets
    return "".join(secrets.choice(chars) for _ in range(n))


def new_code(org):
    for _ in range(20):
        c = _pick(_CODE_CHARS, 6)
        if (not PortalAccount.objects.filter(organization=org, code=c).exists()
                and not User.objects.filter(username__in=[f"t-{c.lower()}", f"g-{c.lower()}"]).exists()):
            return c
    return _pick(_CODE_CHARS, 8)


def temp_password():
    return _pick(_PW_CHARS, 8)


def place_name(org, tenant=None, guest=None) -> str:
    """The hotel a guest stayed at (latest booking, else the company's first hotel) or the mall of a tenant (latest lease, else the first mall); the company name when none exists."""
    from apps.hotel.models import Hotel, Reservation
    from apps.leasing.models import Lease
    from apps.properties.models import Property
    if guest is not None:
        r = Reservation.objects.filter(guest=guest).select_related("hotel").order_by("-id").first()
        h = r.hotel if r else Hotel.objects.filter(organization=org).order_by("id").first()
        return h.name if h else org.name
    ls = Lease.objects.filter(tenant=tenant).exclude(status="draft").select_related("unit__floor__building__property").order_by("-id").first()
    if ls is not None:
        return ls.unit.floor.building.property.name
    p = Property.objects.filter(organization=org, kind="mall").order_by("id").first() or Property.objects.filter(organization=org).order_by("id").first()
    return p.name if p else org.name


def slip(acct, password) -> dict:
    """What is printed for the tenant or guest. The password is shown once: only its hash is stored."""
    org = acct.organization
    res = acct.reservation if acct.reservation_id else None
    return {"stay": res.number if res else "", "valid_until": str(res.check_out) if res else "", "id": acct.id, "kind": "tenant" if acct.tenant_id else "guest", "name": str(acct.tenant) if acct.tenant_id else acct.guest.full_name,
            "place": res.hotel.name if res else place_name(org, acct.tenant if acct.tenant_id else None, acct.guest if acct.guest_id else None),
            "code": acct.code, "username": acct.user.username, "password": password}


@transaction.atomic
def create_account(org, username, password, tenant=None, guest=None, staff=None) -> PortalAccount:
    """Username and password may be left empty: the username then follows the short code and the password is a random temporary one
    (read it from `acct.plain_password`; it is never stored in clear)."""
    if (tenant is None) == (guest is None):
        raise DomainError("Choose either a tenant or a guest.")
    subject = tenant or guest
    if subject.organization_id != org.id:
        raise DomainError("Invalid tenant or guest.")
    code = new_code(org)
    username = (username or "").strip() or f"{'t' if tenant else 'g'}-{code.lower()}"
    if User.objects.filter(username=username).exists():
        raise DomainError("That username is not available.")
    generated = not (isinstance(password, str) and password)
    password = temp_password() if generated else password
    u = User.objects.create_user(username=username, password=password, organization=org,
                                 role=Role.TENANT if tenant else Role.HOTEL_GUEST)
    acct = PortalAccount.objects.create(organization=org, user=u, tenant=tenant, guest=guest, code=code, must_change_password=True)
    acct.plain_password = password
    record_audit(staff, "portal.create", acct, username=username)
    return acct


@transaction.atomic
def reissue(acct, staff=None):
    """A fresh temporary password for the slip (the old one cannot be read back). The person must choose their own at the next sign-in."""
    from apps.core.users_admin import set_user_password
    if acct.ended_at:
        raise DomainError("This stay has ended, so its login is switched off.")
    pw = temp_password()
    set_user_password(acct.user, staff, pw)
    acct.must_change_password = acct.reservation_id is None          # guests keep the temporary password for the stay; tenants choose their own
    if acct.reservation_id:
        acct.stay_password = pw
    if not acct.code:
        acct.code = new_code(acct.organization)
    acct.save(update_fields=["must_change_password", "code", "stay_password"])
    record_audit(staff, "portal.reissue", acct)
    acct.plain_password = pw
    return acct


@transaction.atomic
def issue_stay_login(res, staff=None):
    """The guest's portal login for this stay: made at check-in (once), with a random username and temporary password that are kept with the stay.
    It is switched off at check-out; the next stay of the same guest gets a new username and password."""
    old = PortalAccount.objects.filter(reservation=res, ended_at__isnull=True).select_related("user", "guest", "reservation__hotel").first()
    if old is not None:
        old.plain_password = old.stay_password
        return old
    if res.status != "checked_in":
        raise DomainError("A guest login is made for guests who are checked in.")
    org = res.organization
    code, pw = new_code(org), temp_password()
    u = User.objects.create_user(username=f"g-{code.lower()}", password=pw, organization=org, role=Role.HOTEL_GUEST)
    acct = PortalAccount.objects.create(organization=org, user=u, guest=res.guest, reservation=res, code=code, stay_password=pw, must_change_password=False)
    acct.plain_password = pw
    record_audit(staff, "portal.stay_login", acct, reservation=res.number)
    return acct


@transaction.atomic
def end_stay_logins(res, staff=None):
    """Check-out: the guest's login for this stay stops working. The record stays as history."""
    from django.utils import timezone
    n = 0
    for a in PortalAccount.objects.filter(reservation=res, ended_at__isnull=True).select_related("user"):
        a.user.is_active = False
        a.user.save(update_fields=["is_active"])
        a.ended_at = timezone.now()
        a.save(update_fields=["ended_at"])
        record_audit(staff, "portal.stay_end", a, reservation=res.number)
        n += 1
    return n


@transaction.atomic
def set_active(acct, active, staff=None):
    if active and acct.ended_at:
        raise DomainError("This stay has ended, so its login stays switched off. The guest's next stay gets a new login.")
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
