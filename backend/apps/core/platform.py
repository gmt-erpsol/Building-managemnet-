"""The platform owner ("super admin"): one login that belongs to no company, is created when the application is installed,
creates and configures every company and their administrators, and controls the look of the whole application."""
import re

from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .exceptions import DomainError
from .models import Organization, PlatformSetting, Role, User, record_audit

OWNER_USERNAME = "Administrator"
OWNER_DEFAULT_PASSWORD = "admin"      # temporary: the application warns until it is changed (see MeSerializer.default_password)


def ensure_platform_owner(reset_password=False):
    """Create the platform owner if it does not exist yet. Idempotent: an existing owner keeps its password unless reset_password=True.
    Called after every migrate (install and update) and by `manage.py ensure_platform_owner`."""
    u = User.objects.filter(username__iexact=OWNER_USERNAME).first()
    if u is None:
        u = User(username=OWNER_USERNAME, is_superuser=True, is_staff=True, is_active=True, organization=None,
                 role=Role.COMPANY_ADMIN, first_name="Platform", last_name="Owner")
        u.set_password(OWNER_DEFAULT_PASSWORD)
        u.save()
        return u, "created"
    if not u.is_superuser:
        return u, "conflict"          # a company user already uses this name: never promote it silently
    changed = False
    if reset_password:
        u.set_password(OWNER_DEFAULT_PASSWORD)
        changed = True
    if not u.is_active:
        u.is_active = True
        changed = True
    if changed:
        u.save()
    return u, "reset" if reset_password else ("reactivated" if changed else "exists")


def on_post_migrate(sender, using="default", **kwargs):
    if getattr(sender, "label", "") != "core":
        return
    try:
        ensure_platform_owner()
    except Exception:       # the tables may not exist while an older migration state is being applied
        pass
    try:
        default_classic_sidebar()
    except Exception:
        pass


def default_classic_sidebar():
    """Once, at the first migration that knows this rule: the classic full-height sidebar is the standard. Any saved 'floating' choice
    (from before it was selectable properly) is cleared so the classic bar shows; after that the choice is the owner's and is never touched."""
    marker = "marker:sidebar_classic_default"
    if PlatformSetting.objects.filter(key=marker).exists():
        return
    for row in PlatformSetting.objects.filter(key__startswith=APPEARANCE_KEY):
        st = (row.value or {}).get("style")
        if isinstance(st, dict) and st.get("side_shape") == "floating":
            st.pop("side_shape")
            row.save(update_fields=["value", "updated_at"])
    PlatformSetting.objects.create(key=marker, value={"done": True})


class IsPlatformOwner(BasePermission):
    message = "Only the platform owner can do this."

    def has_permission(self, request, view):
        u = request.user
        return bool(u.is_authenticated and u.is_superuser and u.is_active)


# ------------------------------------------------------------------ appearance (whole application)
APPEARANCE_KEY = "appearance"
MODES = ("light", "dark")
COLOR_KEYS = ("bg", "surface", "text", "muted", "primary", "accent", "side_bg", "side_text", "side_active", "head_bg", "foot_bg", "foot_text")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


STYLE_CHOICES = {"weight": {"normal", "medium", "bold"}, "font": {"standard", "clean", "humanist", "rounded", "serif", "mono"}, "size": {"small", "normal", "large"}, "side_shape": {"floating", "classic"}}
STYLE_RANGES = {"side_alpha": (0, 80), "side_blur": (0, 40), "card_alpha": (0, 50), "label_alpha": (40, 100)}      # transparency of the sidebar and cards (percent), glass blur (pixels)


def clean_style(st):
    """Colour strength (50-150 %), text boldness, font and size. Only these keys, only these values."""
    if not isinstance(st, dict):
        raise DomainError("'style' must be an object.")
    out = {}
    for k, v in st.items():
        if k == "intensity":
            if isinstance(v, bool) or not isinstance(v, int) or not 50 <= v <= 150:
                raise DomainError("Colour strength must be a whole number from 50 to 150.")
            out[k] = v
        elif k in STYLE_RANGES:
            lo, hi = STYLE_RANGES[k]
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                raise DomainError(f"'{k}' must be a whole number from {lo} to {hi}.")
            out[k] = v
        elif k in STYLE_CHOICES:
            if v not in STYLE_CHOICES[k]:
                raise DomainError(f"'{k}' must be one of: {', '.join(sorted(STYLE_CHOICES[k]))}.")
            out[k] = v
        else:
            raise DomainError(f"Unknown style setting '{k}'.")
    return out


def clean_appearance(data):
    if not isinstance(data, dict):
        raise DomainError("Send the colours as an object with 'light' and 'dark'.")
    out = {}
    for mode in MODES:
        block = data.get(mode)
        if block is None:
            continue
        if not isinstance(block, dict):
            raise DomainError(f"'{mode}' must be an object of colours.")
        cleaned = {}
        for k, v in block.items():
            if k not in COLOR_KEYS:
                raise DomainError(f"Unknown colour '{k}'.")
            if v in (None, ""):
                continue                                            # empty = use the standard colour
            if not isinstance(v, str) or not HEX.match(v):
                raise DomainError(f"'{k}' must be a six-digit colour such as #1a2b3c.")
            cleaned[k] = v.lower()
        out[mode] = cleaned
    if data.get("style") is not None:
        out["style"] = clean_style(data["style"])
    name = data.get("preset")
    if name is not None:
        if not isinstance(name, str) or len(name) > 40:
            raise DomainError("Preset name is too long.")
        out["preset"] = name
    return out


def _key(company_id=None):
    return f"{APPEARANCE_KEY}:company:{int(company_id)}" if company_id else APPEARANCE_KEY


def _row(company_id=None):
    return PlatformSetting.objects.filter(key=_key(company_id)).select_related("updated_by").first()


def _company_param(v):
    """Company id from a query/body value, or None for 'all companies'. Unknown companies are refused."""
    if v in (None, "", "all", "null"):
        return None
    if not str(v).isdigit() or not Organization.objects.filter(pk=int(v)).exists():
        raise DomainError("Unknown company.")
    return int(v)


def _merge(base, over):
    if not over:
        return base
    if base is None:
        return over
    out = dict(base)
    for mode in MODES:
        if mode in over or mode in base:
            out[mode] = {**(base.get(mode) or {}), **(over.get(mode) or {})}
    if "style" in over or "style" in base:
        out["style"] = {**(base.get("style") or {}), **(over.get("style") or {})}
    if over.get("preset"):
        out["preset"] = over["preset"]
    return out


def read_appearance(company_id=None):
    """`config` is what a person in that company sees: the look of all companies with the company's own colours laid over it."""
    g, c = _row(None), _row(company_id) if company_id else None
    gv, cv = (g.value if g else None), (c.value if c else None)
    row = c or g
    return {"config": _merge(gv, cv), "global_config": gv, "company_config": cv, "company": company_id,
            "updated_at": row.updated_at if row else None, "updated_by": row.updated_by.username if row and row.updated_by_id else None}


def _write_file(company_id, cfg):
    """Besides the database, every saved look is kept as a small .json file (media/appearance/) that can be copied, backed up or restored."""
    try:
        import json
        from django.conf import settings as dj
        d = dj.MEDIA_ROOT / "appearance"
        d.mkdir(parents=True, exist_ok=True)
        f = d / (f"company-{company_id}.json" if company_id else "all-companies.json")
        if cfg is None:
            f.unlink(missing_ok=True)
        else:
            f.write_text(json.dumps(cfg, indent=2))
    except OSError:
        pass                                                   # the database copy is the one the application uses


class AppearancePublic(APIView):
    """Read by every visitor, including the sign-in page, so the look is the same before and after signing in. ?company=<id> adds that company's own colours."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        try:
            cid = _company_param(request.query_params.get("company"))
        except DomainError:
            cid = None
        d = read_appearance(cid)
        return Response({"config": d["config"], "updated_at": d["updated_at"], "updated_by": d["updated_by"]})


class AppearanceEdit(APIView):
    """Owner only: what is stored for 'all companies' and for one company, to edit either."""
    permission_classes = [IsAuthenticated, IsPlatformOwner]

    def get(self, request):
        return Response(read_appearance(_company_param(request.query_params.get("company"))))


class AppearanceCompanies(APIView):
    permission_classes = [IsAuthenticated, IsPlatformOwner]

    def get(self, request):
        have = {k: v for k, v in PlatformSetting.objects.filter(key__startswith=f"{APPEARANCE_KEY}:company:").values_list("key", "value")}
        return Response([{"id": o.id, "name": o.name, "own_look": _key(o.id) in have, "preset": (have.get(_key(o.id)) or {}).get("preset")}
                         for o in Organization.objects.order_by("name")])


class AppearanceSave(APIView):
    permission_classes = [IsAuthenticated, IsPlatformOwner]

    def put(self, request):
        cid = _company_param(request.data.get("company"))
        cfg = clean_appearance({k: v for k, v in request.data.items() if k != "company"})
        PlatformSetting.objects.update_or_create(key=_key(cid), defaults={"value": cfg, "updated_by": request.user})
        _write_file(cid, cfg)
        record_audit(request.user, "appearance.update", None, organization=None, preset=cfg.get("preset", "custom"), company=cid or "all")
        return Response(read_appearance(cid))

    def delete(self, request):
        cid = _company_param(request.query_params.get("company"))
        PlatformSetting.objects.filter(key=_key(cid)).delete()
        _write_file(cid, None)
        record_audit(request.user, "appearance.reset", None, organization=None, company=cid or "all")
        return Response(read_appearance(cid))


LOOKS_KEY = "appearance:looks"
MAX_LOOKS = 30


def _looks():
    row = PlatformSetting.objects.filter(key=LOOKS_KEY).first()
    return list(row.value) if row and isinstance(row.value, list) else []


class AppearanceLooks(APIView):
    """The owner's own ready-made looks: a name plus the complete light and dark colours, listed beside the built-in looks.
    GET: every saved look (any signed-in person may read, the sign-in page does not need them). POST: save or replace one. DELETE ?name=: remove one."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(_looks())

    def post(self, request):
        if not getattr(request.user, "is_superuser", False):
            raise DomainError("Only the platform owner can save looks.")
        name = str(request.data.get("name") or "").strip()
        if not name or len(name) > 40:
            raise DomainError("Give the look a name of up to 40 characters.")
        cfg = clean_appearance({"light": request.data.get("light") or {}, "dark": request.data.get("dark") or {}, "style": request.data.get("style") or {}})
        note = str(request.data.get("note") or "My look")[:60]
        looks = [l for l in _looks() if l["name"].lower() != name.lower()]
        if len(looks) >= MAX_LOOKS:
            raise DomainError("You can keep up to %d own looks. Remove one first." % MAX_LOOKS)
        looks.append({"name": name, "note": note, "light": cfg.get("light", {}), "dark": cfg.get("dark", {}), "style": cfg.get("style", {})})
        PlatformSetting.objects.update_or_create(key=LOOKS_KEY, defaults={"value": looks, "updated_by": request.user})
        record_audit(request.user, "appearance.look_saved", None, organization=None, name=name)
        return Response(looks)

    def delete(self, request):
        if not getattr(request.user, "is_superuser", False):
            raise DomainError("Only the platform owner can remove looks.")
        name = str(request.query_params.get("name") or "").strip().lower()
        looks = [l for l in _looks() if l["name"].lower() != name]
        PlatformSetting.objects.update_or_create(key=LOOKS_KEY, defaults={"value": looks, "updated_by": request.user})
        record_audit(request.user, "appearance.look_removed", None, organization=None, name=name)
        return Response(looks)


# ------------------------------------------------------------------ own password
class ChangeOwnPassword(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if getattr(request.user, "impersonator", None) is not None:
            raise DomainError("You cannot change a password while impersonating. Return to your own account first.")
        u = User.objects.get(pk=request.user.pk)             # the real row (never the "acting inside a company" copy)
        cur, new = request.data.get("current", ""), request.data.get("new", "")
        if not u.check_password(cur):
            raise DomainError("The current password is not correct.")
        if not isinstance(new, str) or new == "":
            raise DomainError("Enter the new password.")
        u.set_password(new)
        u.save(update_fields=["password"])
        if u.role in ("tenant", "hotel_guest"):
            from apps.portals.models import PortalAccount
            PortalAccount.objects.filter(user=u).update(must_change_password=False)      # the temporary password handed out by staff is now replaced
        record_audit(u, "user.password_change", u, organization=u.organization)
        return Response({"ok": True})
