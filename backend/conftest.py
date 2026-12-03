from datetime import date

import pytest
from rest_framework.test import APIClient

from apps.accounting.seed import create_fiscal_year, seed_default_chart
from apps.core.models import MODULE_KEYS, ModuleEntitlement, Organization, Role, User

TODAY = date(2026, 3, 15)  # inside FY2026 (calendar-year fiscal year created below)


def make_org(name, slug):
    org = Organization.objects.create(name=name, slug=slug)
    for m in MODULE_KEYS:
        ModuleEntitlement.objects.create(organization=org, module=m, enabled=True)
    seed_default_chart(org)
    create_fiscal_year(org, date(2026, 1, 1), "FY2026")
    from apps.accounting.models import AccountingSettings
    AccountingSettings.objects.update_or_create(organization=org, defaults={"vat_mode": "not_registered"})   # tests state their position; the VAT guard has its own tests
    return org


def make_user(org, role, username):
    return User.objects.create_user(username, password="x-strong-pass-123", organization=org, role=role)


def client_for(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def org(db):
    return make_org("Alpha Malls", "alpha")


@pytest.fixture
def org2(db):
    return make_org("Beta Hotels", "beta")


@pytest.fixture
def admin(org):
    return make_user(org, Role.COMPANY_ADMIN, "admin_a")


@pytest.fixture
def admin2(org2):
    return make_user(org2, Role.COMPANY_ADMIN, "admin_b")


@pytest.fixture
def api(admin):
    return client_for(admin)


@pytest.fixture
def api2(admin2):
    return client_for(admin2)


# ---------------- shared fixtures for leasing / billing / hotel ----------------
import itertools
import types as _types
from decimal import Decimal

from apps.accounting.models import Account, TaxRate
from apps.leasing.models import Lease, Tenant
from apps.properties.models import Building, Floor, Property, Unit

_n = itertools.count(1)


@pytest.fixture
def vat(org):
    """A tax rate stored as configuration data (tests never rely on a hard-coded rate)."""
    return TaxRate.objects.create(organization=org, code="VAT", name="VAT (test configuration)",
                                  rate_percent=Decimal("15"), effective_from=date(2026, 1, 1),
                                  payable_account=Account.objects.get(organization=org, code="2200"))


@pytest.fixture
def mall(org):
    p = Property.objects.create(organization=org, code="M1", name="Test Mall", kind="mall")
    b = Building.objects.create(organization=org, property=p, code="A", name="Block A")
    f = Floor.objects.create(organization=org, building=b, level=0, name="Ground", intended_usage="retail")
    u1 = Unit.objects.create(organization=org, floor=f, code="S1", area_sqm=100, base_rate_per_sqm=100)
    u2 = Unit.objects.create(organization=org, floor=f, code="S2", area_sqm=50, base_rate_per_sqm=100)
    return _types.SimpleNamespace(property=p, building=b, floor=f, unit=u1, unit2=u2)


def mk_tenant(org, name="Acme Trading", approved=True, **kw):
    return Tenant.objects.create(organization=org, legal_name=name, status="approved" if approved else "pending", **kw)


def mk_lease(org, tenant, unit, **kw):
    d = dict(contract_no=f"LS-T-{next(_n)}", start_date=date(2026, 1, 1), end_date=date(2027, 12, 31),
             rent_commencement_date=date(2026, 1, 1), monthly_rent=Decimal("10000"), service_charge=Decimal("500"),
             escalation_percent=Decimal("10"), escalation_months=12)
    d.update(kw)
    return Lease.objects.create(organization=org, tenant=tenant, unit=unit, **d)


@pytest.fixture
def tenant(org):
    return mk_tenant(org)


@pytest.fixture
def active_lease(org, tenant, mall):
    from apps.leasing.services import activate_lease
    return activate_lease(mk_lease(org, tenant, mall.unit))


@pytest.fixture
def hotel(org, vat):
    from apps.hotel.models import Hotel, Room, RoomType
    p = Property.objects.create(organization=org, code="H1", name="Test Hotel", kind="hotel")
    b = Building.objects.create(organization=org, property=p, code="H", name="Hotel block")
    f = Floor.objects.create(organization=org, building=b, level=3, name="Third", intended_usage="hotel")
    h = Hotel.objects.create(organization=org, property=p, code="TH", name="Test Hotel")
    rt = RoomType.objects.create(organization=org, hotel=h, name="Standard", base_rate=Decimal("2000"), max_occupancy=2)
    r1 = Room.objects.create(organization=org, hotel=h, floor=f, room_type=rt, number="301")
    r2 = Room.objects.create(organization=org, hotel=h, floor=f, room_type=rt, number="302")
    return _types.SimpleNamespace(hotel=h, rt=rt, r1=r1, r2=r2, floor=f)
