"""Impersonation: sign in as another user to see exactly what that person sees (testing roles, permissions and reported problems).

Who may: the platform owner, for every staff user of every company; a company administrator, only when the platform owner switched the
company setting `security.company_admin_impersonation` on, only inside their own company and never on another administrator.
The impersonation token is a normal token of the target user with an extra claim `imp` (the real person). It lasts 2 hours, cannot be used
to impersonate again or to change a password, and stops working the moment the real person is no longer allowed. Everything done is
recorded in the audit trail with `impersonated_by`."""
from datetime import timedelta

from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from .auth import fingerprint
from .companies import is_platform_admin
from .exceptions import DomainError
from .models import PORTAL_ROLES, Role, User, record_audit
from .settings_store import get_setting

SETTING = "security.company_admin_impersonation"
LIFETIME = timedelta(hours=2)


def may_use(actor) -> bool:
    """Does this person have the feature at all (the button is shown)?"""
    if not (actor and actor.is_authenticated) or getattr(actor, "impersonator", None) is not None:
        return False
    if is_platform_admin(actor):
        return True
    return bool(actor.organization_id and actor.role == Role.COMPANY_ADMIN and get_setting(actor.organization, SETTING))


def check(actor, target):
    """Raise DomainError unless `actor` may impersonate `target`."""
    if getattr(actor, "impersonator", None) is not None:
        raise DomainError("You are already impersonating someone. Return to your own account first.")
    if not may_use(actor):
        raise DomainError("You are not allowed to impersonate users. The platform owner can switch this on for company administrators (System administration → Settings).")
    if target.pk == actor.pk:
        raise DomainError("You cannot impersonate yourself.")
    if target.is_superuser or target.role in PORTAL_ROLES:
        raise DomainError("This login cannot be impersonated.")
    if not target.is_active:
        raise DomainError("This login is switched off. Enable it first.")
    if not is_platform_admin(actor):
        if target.organization_id != actor.organization_id:
            raise DomainError("You can only impersonate users of your own company.")
        if target.role == Role.COMPANY_ADMIN:
            raise DomainError("A company administrator cannot impersonate another administrator.")


def still_allowed(real, ifp=None) -> bool:
    """Checked on every request made with an impersonation token."""
    return bool(real and real.is_active and (ifp is None or ifp == fingerprint(real)) and may_use(real))


def start(actor, target):
    check(actor, target)
    refresh = RefreshToken.for_user(target)
    refresh["fp"] = fingerprint(target)
    refresh["imp"] = actor.pk
    refresh["ifp"] = fingerprint(actor)               # the real person changed password or role: the impersonation ends
    refresh.set_exp(lifetime=LIFETIME)
    record_audit(actor, "impersonate.start", target, organization=target.organization, target=target.username)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


class StopImpersonation(APIView):
    """Called with the impersonation token just before the browser goes back to the real person's own session (for the audit trail)."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        real = getattr(request.user, "impersonator", None)
        if real is not None:
            record_audit(real, "impersonate.stop", request.user, organization=request.user.organization, target=request.user.username)
        return Response({"ok": True})
