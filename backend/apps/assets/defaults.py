"""Standard depreciation classes installed for every company (like the default chart of accounts).
They follow common accounting practice (IAS 16 style: straight-line over the expected useful life with a realistic residual value).
They are only a starting point: edit, deactivate or add classes in Depreciation setup. Tax depreciation rates differ by country and are NOT
assumed here; the company's accountant must confirm the lives and rates. Changing a class never rewrites assets already registered."""
from decimal import Decimal

from .models import AssetCategory, DepreciationMethod as M

MARKER = "asset_classes_v1"

# code, name, method, life_months, rate_percent, salvage_percent
STANDARD = [
    ("LAND", "Land (not depreciated)", M.NONE, None, None, 0),
    ("CWIP", "Construction in progress (not depreciated)", M.NONE, None, None, 0),
    ("BLDG", "Buildings and structures (40 years)", M.STRAIGHT_LINE, 480, None, 0),
    ("FITOUT", "Building improvements and fit-out (10 years)", M.STRAIGHT_LINE, 120, None, 0),
    ("PLANT", "Plant, lifts, generators and HVAC (10 years)", M.STRAIGHT_LINE, 120, None, 5),
    ("HOTEQ", "Hotel, kitchen and laundry equipment (8 years)", M.STRAIGHT_LINE, 96, None, 0),
    ("FURN", "Furniture and fittings (10 years)", M.STRAIGHT_LINE, 120, None, 0),
    ("OFFEQ", "Office equipment (5 years)", M.STRAIGHT_LINE, 60, None, 0),
    ("COMP", "Computers and IT equipment (4 years)", M.STRAIGHT_LINE, 48, None, 0),
    ("VEH", "Motor vehicles (5 years, 10% residual)", M.STRAIGHT_LINE, 60, None, 10),
    ("TOOLS", "Tools and small equipment (5 years)", M.STRAIGHT_LINE, 60, None, 0),
    ("SOFT", "Software and licences (3 years)", M.STRAIGHT_LINE, 36, None, 0),
]


def install_standard_classes(org, only_missing=True):
    """Create the standard classes that are not there yet (matched by code). Never changes or removes an existing class. Returns the number created."""
    have = set(AssetCategory.objects.filter(organization=org).values_list("code", flat=True))
    made = 0
    for code, name, method, life, rate, salv in STANDARD:
        if code in have:
            continue
        AssetCategory.objects.create(organization=org, code=code, name=name, method=method, life_months=life,
                                     rate_percent=rate, salvage_percent=Decimal(salv))
        made += 1
    return made


def ensure_defaults_once(org):
    """Install the standard classes the first time a company is looked at (existing companies get them too), and never again,
    so classes the company deletes on purpose do not come back. The 'Load standard classes' button adds missing ones on demand."""
    from apps.accounting.rules import get_settings
    s = get_settings(org)
    done = list(s.seeded_events or [])
    if MARKER in done:
        return 0
    n = install_standard_classes(org)
    s.seeded_events = sorted(set(done) | {MARKER})
    s.save(update_fields=["seeded_events"])
    return n
