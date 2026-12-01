"""Configurable tax lookup. No tax rate is hard-coded: rates live in the TaxRate table with effective dates."""
from django.db.models import Q

from .models import TaxRate
from .services import D, ZERO, mapped_account


def tax_rate_for(org, on_date, code="VAT"):
    return (TaxRate.objects.filter(organization=org, code=code, is_withholding=False, effective_from__lte=on_date)
            .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=on_date)).order_by("-effective_from").first())


def calc_tax(org, net, on_date, code="VAT", applicable=True):
    """Tax-exclusive pricing: returns (tax_amount, rate_row_or_None). No configured rate -> zero tax."""
    if not applicable:
        return ZERO, None
    rate = tax_rate_for(org, on_date, code)
    if rate is None:
        return ZERO, None
    return D(D(net) * rate.rate_percent / 100), rate


def tax_account(org, rate):
    return rate.payable_account if rate is not None and rate.payable_account_id else mapped_account(org, "vat_payable")


def price_split(org, amount, on_date, inclusive=None, code="VAT", applicable=True):
    """Return (net, tax, rate) for an entered amount. Tax-exclusive: amount is net. Tax-inclusive: amount is gross and the tax is carved out of it.
    `inclusive=None` follows the company's setting (Accounting rules -> Settings -> prices include tax)."""
    amount = D(amount)
    if inclusive is None:
        from .rules import get_settings
        inclusive = get_settings(org).prices_include_tax
    rate = tax_rate_for(org, on_date, code) if applicable else None
    if rate is None:
        return amount, ZERO, None
    if inclusive:
        tax = D(amount * rate.rate_percent / (100 + rate.rate_percent))
        return amount - tax, tax, rate
    return amount, D(amount * rate.rate_percent / 100), rate
