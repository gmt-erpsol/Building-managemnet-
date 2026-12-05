import pytest
from apps.construction.models import CostCode
from apps.construction.seed import STANDARD_COST_CODES, seed_default_cost_codes
from apps.core.models import Organization

pytestmark = pytest.mark.django_db


def test_seed_adds_standard_codes_and_is_repeatable():
    org = Organization.objects.create(name="Seed Co", slug="seed-co")
    n = seed_default_cost_codes(org)
    total = sum(1 + len(k) for *_, k in STANDARD_COST_CODES)
    assert n == total and CostCode.objects.filter(organization=org).count() == total
    assert seed_default_cost_codes(org) == 0
    assert CostCode.objects.get(organization=org, code="06.10").parent.code == "06"


def test_seed_keeps_a_company_own_edits():
    org = Organization.objects.create(name="Own Co", slug="own-co")
    CostCode.objects.create(organization=org, code="06.10", name="My concrete", category="materials", capitalizable=False)
    seed_default_cost_codes(org)
    c = CostCode.objects.get(organization=org, code="06.10")
    assert c.name == "My concrete" and c.capitalizable is False


def test_classic_sidebar_is_default_and_floating_reset_once():
    from apps.core.models import PlatformSetting
    from apps.core.platform import APPEARANCE_KEY, default_classic_sidebar
    PlatformSetting.objects.filter(key="marker:sidebar_classic_default").delete()
    PlatformSetting.objects.update_or_create(key=APPEARANCE_KEY, defaults={"value": {"style": {"side_shape": "floating", "weight": "bold"}}})
    default_classic_sidebar()
    assert PlatformSetting.objects.get(key=APPEARANCE_KEY).value["style"] == {"weight": "bold"}
    PlatformSetting.objects.filter(key=APPEARANCE_KEY).update(value={"style": {"side_shape": "floating"}})
    default_classic_sidebar()                                   # second time: the owner's choice stays
    assert PlatformSetting.objects.get(key=APPEARANCE_KEY).value["style"]["side_shape"] == "floating"


def test_cost_code_list_names_the_group():
    from rest_framework.test import APIClient
    from apps.core.models import Role, User
    org = Organization.objects.create(name="Grp Co", slug="grp-co")
    u = User.objects.create_user("grpadmin", password="x-Pass-12345", organization=org, role=Role.COMPANY_ADMIN)
    seed_default_cost_codes(org)
    from apps.construction.serializers import CostCodeSerializer
    d = CostCodeSerializer(CostCode.objects.get(organization=org, code="06.10")).data
    assert d["group"].startswith("06 ") and d["group_code"] == "06"
    assert CostCodeSerializer(CostCode.objects.get(organization=org, code="06")).data["group_code"] == "06"
