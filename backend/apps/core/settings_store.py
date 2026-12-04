"""Company configuration values. Add a key here and it appears on the System Administration → Settings screen automatically."""
import re
from datetime import date

from .exceptions import DomainError
from .models import SystemSetting

# key: (group, label, type, default, help, public)   public values are sent to the browser with the user's profile.
SETTINGS = {
    "portals.guest_login_on_check_in": ("Guest portal", "Make a guest portal login at every check-in", "bool", True, "One login per stay, switched off at check-out. The slip is shown to print right after check-in.", False),
    "brand.footer_enabled": ("Footer", "Show the footer on every page", "bool", True, "Turn the bottom bar on or off.", True),
    "brand.footer_left": ("Footer", "Footer text (left)", "str", "© {year}, Powered by TRIPLEVOX ENGINEERING PLC", "{year} is replaced by the current year.", True),
    "brand.footer_right": ("Footer", "Footer text (right)", "str", "TripleVox Engineering PLC", "Shown on the right-hand side.", True),
    "brand.footer_link": ("Footer", "Footer link (optional)", "str", "", "Web address the right-hand text opens, e.g. https://example.com", True),
    "brand.footer_color": ("Footer", "Footer highlight colour", "color", "#0f9d58", "Colour of the company name in the footer.", True),
    "brand.primary_color": ("Look and feel", "Brand colour (optional)", "color", "", "Six-digit colour such as #0f9d58. Empty = standard theme colour.", True),
    "ui.sidebar_default": ("Look and feel", "Menu groups when someone opens the app", "choice:collapsed|expanded", "collapsed", "Collapsed = only the group names are shown until someone opens one.", True),
    "security.idle_timeout_minutes": ("Security", "Sign out after minutes of no activity", "int:0:1440", 0, "0 = never sign out automatically.", True),
    "security.open_read_access": ("Security", "Let every staff role read everything", "bool", False, "Off (recommended): each role reads only the modules meant for it, and journals, statements and supplier bills only finance, management and audit. On: every staff login can read all data, as in the earliest versions.", False),
    "security.company_admin_impersonation": ("Security", "Let this company's administrators impersonate their staff", "bool", False, "Only the platform owner can change this. On: a company administrator gets an Impersonate button on staff users (not on other administrators) to see the application exactly as that person sees it, for testing roles and permissions. Everything done is recorded under both names. The platform owner can always impersonate.", False),
    "hr.pension_employee_percent": ("Payroll", "Employee pension contribution (% of basic salary)", "int:0:30", 7, "Deducted from the employee's pay. Check the current law with your accountant.", False),
    "hr.pension_employer_percent": ("Payroll", "Employer pension contribution (% of basic salary)", "int:0:30", 11, "Paid by the company on top of the salary.", False),
    "hr.pension_reduces_taxable": ("Payroll", "Employee pension reduces taxable income", "bool", False, "Switch on only if your tax adviser confirms it applies.", False),
}


# settings only the platform owner may change (a company administrator sees them but cannot switch them)
OWNER_ONLY = {"security.company_admin_impersonation"}


def _coerce(key, raw):
    group, label, typ, default, *_ = SETTINGS[key]
    if typ == "bool":
        if isinstance(raw, bool):
            return raw
        raise DomainError(f"'{label}' must be on or off.")
    if typ == "str":
        v = str(raw if raw is not None else "").strip()
        if len(v) > 200:
            raise DomainError(f"'{label}' is too long (200 characters at most).")
        return v
    if typ == "color":
        v = str(raw or "").strip()
        if v and not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            raise DomainError(f"'{label}' must look like #0f9d58 (or be empty).")
        return v
    if typ.startswith("choice:"):
        opts = typ.split(":", 1)[1].split("|")
        if raw not in opts:
            raise DomainError(f"'{label}' must be one of: {', '.join(opts)}.")
        return raw
    if typ.startswith("int:"):
        _, lo, hi = typ.split(":")
        try:
            v = int(raw)
        except (TypeError, ValueError):
            raise DomainError(f"'{label}' must be a whole number.")
        if not int(lo) <= v <= int(hi):
            raise DomainError(f"'{label}' must be between {lo} and {hi}.")
        return v
    raise DomainError("Unknown setting type.")


def get_setting(org, key):
    row = SystemSetting.objects.filter(organization=org, key=key).first()
    return row.value.get("v", SETTINGS[key][3]) if row and isinstance(row.value, dict) and "v" in row.value else SETTINGS[key][3]


def all_settings(org, public_only=False):
    rows = {r.key: r.value.get("v") for r in SystemSetting.objects.filter(organization=org) if isinstance(r.value, dict) and "v" in r.value}
    out = {}
    for k, (_g, _l, _t, default, _h, public) in SETTINGS.items():
        if public_only and not public:
            continue
        out[k] = rows.get(k, default)
    return out


def set_settings(org, values):
    clean = {}
    for k, v in values.items():
        if k not in SETTINGS:
            raise DomainError(f"Unknown setting '{k}'.")
        clean[k] = _coerce(k, v)
    before = all_settings(org)
    for k, v in clean.items():
        SystemSetting.objects.update_or_create(organization=org, key=k, defaults={"value": {"v": v}})
    return {k: (before[k], v) for k, v in clean.items() if before[k] != v}


def footer_year():
    return date.today().year
