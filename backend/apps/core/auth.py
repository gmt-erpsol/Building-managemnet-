"""JWT sign-in, revocation of old tokens, and the platform owner's "work inside a company" switch (X-Company header)."""
import hashlib

from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import Organization, User


def fingerprint(user) -> str:
    """Changes whenever the password, role, custom role or active flag changes, so tokens issued before are no longer accepted."""
    raw = f"{user.password}|{user.role}|{user.custom_role_id or ''}|{int(bool(user.is_active))}"
    return hashlib.sha256(raw.encode()).hexdigest()[:20]


class PlatformJWTAuthentication(JWTAuthentication):
    def authenticate(self, request):
        res = super().authenticate(request)
        if res is None:
            return None
        user, token = res
        if token.get("fp") != fingerprint(user):         # password or role changed (or an old token): sign in again
            raise AuthenticationFailed("Your session is no longer valid. Please sign in again.")
        imp = token.get("imp")
        if imp:                                           # signed in as someone else: the real person must still be allowed to do so
            from . import impersonation
            real = User.objects.filter(pk=imp).first()
            if not impersonation.still_allowed(real, token.get("ifp")):
                raise AuthenticationFailed("The impersonation has ended. Please sign in again.")
            user.impersonator = real
        cid = (request.META.get("HTTP_X_COMPANY") or "").strip()
        if user.is_superuser and cid.isdigit():          # only the platform owner can act inside a company
            org = Organization.objects.filter(pk=int(cid)).first()
            if org is not None:
                user.act_in(org)
        return user, token
