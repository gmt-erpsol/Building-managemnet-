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


def ensure_tax_ready(org, on_date):
    """A company that has not said whether it charges VAT, and has no VAT rate, may not issue its FIRST invoice: otherwise it would silently
    invoice without VAT. Once the company has stated its position (or already invoices), this never blocks."""
    from django.apps import apps
    from .rules import get_settings
    st = get_settings(org)
    if st.vat_mode == "not_registered" or tax_rate_for(org, on_date) is not None:
        return
    if st.vat_mode == "registered":
        from apps.core.exceptions import DomainError
        raise DomainError("This company is marked VAT-registered but has no VAT rate valid on %s. Add the VAT rate (Accounting → Tax rates)." % on_date)
    if not (apps.get_model("billing", "Invoice").objects.filter(organization=org).exists() or apps.get_model("hotel", "FolioCharge").objects.filter(organization=org).exists()):
        from apps.core.exceptions import DomainError
        raise DomainError("Before the first invoice: add the VAT rate (Accounting → Tax rates), or set the company to 'Not VAT-registered' (Accounting → Settings → VAT).")


def suggest_withholding(org, base, on_date, code=None):
    """Suggested withholding on `base` (the amount EXCLUDING VAT). Uses the company's own withholding rate rows; returns 0 below the row's threshold.
    No rate is built in: finance enters the rates and thresholds its tax adviser confirms."""
    qs = TaxRate.objects.filter(organization=org, is_withholding=True, effective_from__lte=on_date).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=on_date))
    if code:
        qs = qs.filter(code=code)
    rate = qs.order_by("-effective_from").first()
    base = D(base)
    if rate is None or base < rate.threshold:
        return {"amount": ZERO, "rate": rate, "reason": "no withholding rate set up" if rate is None else "below the threshold"}
    return {"amount": D(base * rate.rate_percent / 100), "rate": rate, "reason": ""}


def withholding_for_supplier(org, supplier, base, on_date):
    """Withholding on a supplier payment when the company works in automatic mode. `base` excludes VAT. A supplier without a TIN is charged the
    company's no-TIN percent (default 30); otherwise the company's own rate row (code in settings, or the rate in force) and its threshold apply."""
    from .rules import get_settings
    st = get_settings(org)
    base = D(base)
    if base <= 0:
        return ZERO
    if not (getattr(supplier, "tin", "") or "").strip():
        return D(base * st.wht_no_tin_percent / 100)
    return suggest_withholding(org, base, on_date, st.wht_supplier_code or None)["amount"]


def max_tenant_withholding(org, amount, on_date):
    """Upper limit of tax a tenant may withhold from a payment of `amount` when the company works in automatic mode: the withholding rate x the
    amount (the tax base is the part without VAT, so this is never exceeded by a correct certificate). No withholding rate set up -> nothing."""
    from .rules import get_settings
    st = get_settings(org)
    qs = TaxRate.objects.filter(organization=org, is_withholding=True, effective_from__lte=on_date).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=on_date))
    if st.wht_tenant_code:
        qs = qs.filter(code=st.wht_tenant_code)
    rate = qs.order_by("-effective_from").first()
    return ZERO if rate is None else D(D(amount) * rate.rate_percent / 100)


def absorbed_split(org, amount, on_date, code="VAT", applicable=True):
    """Return (net, tax, rate) when the landlord pays the tax OUT OF the agreed amount: the tenant pays exactly `amount`; tax = rate% of that
    amount, and the landlord keeps the rest (agreed 10,000 at 15% -> tax 1,500, landlord's income 8,500)."""
    amount = D(amount)
    if applicable and code == "VAT":
        ensure_tax_ready(org, on_date)
    rate = tax_rate_for(org, on_date, code) if applicable else None
    if rate is None:
        return amount, ZERO, None
    tax = D(amount * rate.rate_percent / 100)
    return amount - tax, tax, rate


def price_split(org, amount, on_date, inclusive=None, code="VAT", applicable=True):
    """Return (net, tax, rate) for an entered amount. Tax-exclusive: amount is net. Tax-inclusive: amount is gross and the tax is carved out of it.
    `inclusive=None` follows the company's setting (Accounting rules -> Settings -> prices include tax)."""
    amount = D(amount)
    if inclusive is None:
        from .rules import get_settings
        inclusive = get_settings(org).prices_include_tax
    if applicable and code == "VAT":
        ensure_tax_ready(org, on_date)
    rate = tax_rate_for(org, on_date, code) if applicable else None
    if rate is None:
        return amount, ZERO, None
    if inclusive:
        tax = D(amount * rate.rate_percent / (100 + rate.rate_percent))
        return amount - tax, tax, rate
    return amount, D(amount * rate.rate_percent / 100), rate
