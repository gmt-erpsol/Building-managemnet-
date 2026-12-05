"""Standard construction cost codes every company starts with (a two-level work breakdown: a group and its codes).
Safe to run again: codes a company already has are left exactly as they are; only missing ones are added."""
from .models import CostCode

# (group code, group name, category, capitalizable, [(code, name), ...])
STANDARD_COST_CODES = [
    ("01", "Land and acquisition", "professional", True, [("01.10", "Land purchase"), ("01.20", "Title, transfer and registration fees"), ("01.30", "Survey and boundary demarcation"), ("01.40", "Legal fees"), ("01.50", "Compensation and relocation")]),
    ("02", "Design and professional fees", "professional", True, [("02.10", "Architectural design"), ("02.20", "Structural engineering"), ("02.30", "Mechanical and electrical design"), ("02.40", "Quantity surveying"), ("02.50", "Project and construction management"), ("02.60", "Supervision and inspection"), ("02.70", "Soil investigation and testing")]),
    ("03", "Permits and regulatory", "permits", True, [("03.10", "Building permit"), ("03.20", "Environmental approvals"), ("03.30", "Utility connection fees"), ("03.40", "Fire safety approval"), ("03.50", "Occupancy certificate")]),
    ("04", "Site preparation", "contractor", True, [("04.10", "Site clearing"), ("04.20", "Demolition"), ("04.30", "Excavation and earthworks"), ("04.40", "Fencing and site security"), ("04.50", "Temporary roads and access")]),
    ("05", "Foundations and substructure", "contractor", True, [("05.10", "Footings and foundations"), ("05.20", "Basement and retaining walls"), ("05.30", "Piling"), ("05.40", "Ground slab")]),
    ("06", "Structure", "contractor", True, [("06.10", "Concrete works"), ("06.20", "Reinforcement steel"), ("06.30", "Formwork"), ("06.40", "Structural steel"), ("06.50", "Masonry and blockwork"), ("06.60", "Roof structure")]),
    ("07", "Building envelope", "contractor", True, [("07.10", "Roofing and waterproofing"), ("07.20", "External walls and cladding"), ("07.30", "Windows and external doors"), ("07.40", "Insulation")]),
    ("08", "Mechanical, electrical and plumbing", "contractor", True, [("08.10", "Electrical installation"), ("08.20", "Plumbing and drainage"), ("08.30", "HVAC and ventilation"), ("08.40", "Fire fighting and alarm"), ("08.50", "Lifts and escalators"), ("08.60", "Generator and backup power"), ("08.70", "Solar and water heating"), ("08.80", "CCTV, access control and data cabling")]),
    ("09", "Finishes", "contractor", True, [("09.10", "Plastering and rendering"), ("09.20", "Floor and wall tiling"), ("09.30", "Painting"), ("09.40", "Ceilings"), ("09.50", "Internal doors and joinery"), ("09.60", "Sanitary ware and fittings"), ("09.70", "Kitchen units")]),
    ("10", "External works", "contractor", True, [("10.10", "Roads and paving"), ("10.20", "Parking"), ("10.30", "Landscaping"), ("10.40", "Boundary wall and gates"), ("10.50", "Drainage and septic or sewer"), ("10.60", "Water tank and borehole")]),
    ("11", "Furniture, fixtures and equipment", "equipment", True, [("11.10", "Furniture"), ("11.20", "Appliances and equipment"), ("11.30", "Signage"), ("11.40", "Hotel linen and operating equipment")]),
    ("12", "Materials", "materials", True, [("12.10", "Cement"), ("12.20", "Sand and aggregate"), ("12.30", "Timber"), ("12.40", "Hardware and consumables"), ("12.50", "Fuel and lubricants")]),
    ("13", "Labour", "labour", True, [("13.10", "Skilled labour"), ("13.20", "Unskilled labour"), ("13.30", "Daily labour"), ("13.40", "Subcontractor labour")]),
    ("14", "Equipment and transport", "equipment", True, [("14.10", "Equipment hire"), ("14.20", "Scaffolding"), ("14.30", "Transport and haulage"), ("14.40", "Loading and offloading")]),
    ("15", "Site overhead", "site_overhead", True, [("15.10", "Site office and storage"), ("15.20", "Site utilities (power, water)"), ("15.30", "Safety and protective equipment"), ("15.40", "Site insurance"), ("15.50", "Site staff")]),
    ("16", "Finance and general overhead", "general_overhead", False, [("16.10", "Loan interest and bank charges"), ("16.20", "Head-office overhead"), ("16.30", "Marketing and sales"), ("16.40", "Insurance (all risks)")]),
    ("17", "Contingency and claims", "contingency", True, [("17.10", "Contingency allowance"), ("17.20", "Variations and change orders"), ("17.30", "Defects and rectification"), ("17.40", "Retention released")]),
]


def seed_default_cost_codes(org):
    """Add any standard code the company does not have yet. Returns how many were added."""
    have = {c.code: c for c in CostCode.objects.filter(organization=org)}
    added = 0
    for code, name, cat, cap, kids in STANDARD_COST_CODES:
        parent = have.get(code)
        if parent is None:
            parent = have[code] = CostCode.objects.create(organization=org, code=code, name=name, category=cat, capitalizable=cap)
            added += 1
        for kc, kn in kids:
            if kc not in have:
                have[kc] = CostCode.objects.create(organization=org, code=kc, name=kn, category=cat, capitalizable=cap, parent=parent)
                added += 1
    return added


def on_post_migrate(sender, using="default", **kwargs):
    """Installation and every migration: give each existing company the standard cost codes it is missing."""
    if getattr(sender, "label", "") != "construction":
        return
    try:
        from apps.core.models import Organization
        for org in Organization.objects.all():
            seed_default_cost_codes(org)
    except Exception:       # tables may not exist while an older migration state is being applied
        pass
