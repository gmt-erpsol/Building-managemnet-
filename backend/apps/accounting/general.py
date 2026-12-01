"""General cash / bank / expense / transfer transactions posted through the rules engine (events general.receipt, general.payment,
general.expense, general.transfer). The user names the other account; the rule decides the rest."""
from django.db import transaction

from apps.core.exceptions import DomainError
from apps.core.models import record_audit

from . import rules
from .models import Account
from .services import D
from .tax import price_split, tax_account


def _account(org, ref, what):
    # an integer is the account's id; text is its code
    a = Account.objects.filter(organization=org, pk=ref).first() if isinstance(ref, int) else Account.objects.filter(organization=org, code=str(ref or "")).first()
    if a is None or not a.is_active or not a.is_postable:
        raise DomainError(f"Choose an active posting account for {what}.")
    return a


@transaction.atomic
def post_general(org, kind, on, amount, *, method="bank_transfer", account=None, to_account=None, from_account=None, vat=False, inclusive=None,
                 memo="", building=None, floor=None, cost_center=None, user=None, reference=""):
    amount = D(amount)
    if amount <= 0:
        raise DomainError("Amount must be greater than zero.")
    ctx, dims = rules.place_context(building, floor, None, cost_center)
    desc = memo or kind
    if kind == "transfer":
        a_to, a_from = _account(org, to_account, "the receiving account"), _account(org, from_account, "the giving account")
        if a_to.id == a_from.id:
            raise DomainError("Choose two different accounts.")
        comps = [{"role": "to", "amount": amount, "account": a_to, "description": desc}, {"role": "from", "amount": amount, "account": a_from, "description": desc}]
        event = "general.transfer"
    else:
        other = _account(org, account, "the other side of the entry")
        net, tax, rate = price_split(org, amount, on, inclusive, applicable=vat)
        total = net + tax
        settle = {"role": "settlement", "amount": total, "account": rules.method_account(org, method), "description": reference or desc}
        taxc = [{"role": "tax", "amount": tax, "account": tax_account(org, rate), "description": f"Tax: {desc}"}] if tax else []
        if kind == "receipt":
            event, comps = "general.receipt", [settle, {"role": "income", "amount": net, "account": other, "description": desc}] + taxc
        elif kind == "payment":
            event, comps = "general.payment", [settle, {"role": "debit", "amount": net, "account": other, "description": desc}] + taxc
        elif kind == "expense":
            event, comps = "general.expense", [settle, {"role": "expense", "amount": net, "account": other, "description": desc}] + taxc
        else:
            raise DomainError("Kind must be receipt, payment, expense or transfer.")
    je = rules.post_event(org, event, on, comps, ctx=ctx, dims=dims, memo=desc, user=user, source_type="general_" + kind)
    record_audit(user, f"general.{kind}", je, amount=str(amount))
    return je
