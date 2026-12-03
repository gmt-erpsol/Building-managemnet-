"""Batch 48: the supplier payment form suggests withholding for the withholding TYPE the user picks (goods vs services)."""
from datetime import date
from decimal import Decimal as D

from apps.accounting.models import TaxRate


def _rates(org):
    TaxRate.objects.create(organization=org, code="WHT_GOODS", name="Withholding on goods (test)", rate_percent=D("3"), effective_from=date(2026, 1, 1), is_withholding=True, threshold=D("20000"))
    TaxRate.objects.create(organization=org, code="WHT_SERV", name="Withholding on services (test)", rate_percent=D("3"), effective_from=date(2026, 1, 1), is_withholding=True, threshold=D("10000"))


def test_suggestion_follows_the_chosen_code_and_its_own_threshold(org, api):
    _rates(org)
    q = lambda code, base: api.get("/api/v1/accounting/withholding-suggestion/", {"base": base, "date": "2026-03-01", "code": code}).data
    assert D(str(q("WHT_SERV", "12000")["amount"])) == D("360.00")      # services: 12,000 is above its 10,000 threshold
    assert D(str(q("WHT_GOODS", "12000")["amount"])) == D("0")          # goods: below its 20,000 threshold
    assert q("WHT_GOODS", "25000")["code"] == "WHT_GOODS" and D(str(q("WHT_GOODS", "25000")["amount"])) == D("750.00")


def test_unknown_code_gives_zero_and_says_why(org, api):
    r = api.get("/api/v1/accounting/withholding-suggestion/", {"base": "50000", "date": "2026-03-01", "code": "NOPE"}).data
    assert D(str(r["amount"])) == D("0") and r["note"]
