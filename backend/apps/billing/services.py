from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Sum

from apps.accounting import rules
from apps.accounting import services as acc
from apps.accounting.services import D, ZERO
from apps.accounting.tax import absorbed_split, calc_tax, ensure_tax_ready, price_split, tax_account, tax_rate_for
from apps.accounting.models import AccountType
from apps.core.exceptions import DomainError
from apps.core.ledger_util import ensure_mapped_account
from apps.core.models import record_audit
from apps.core.numbering import next_number
from apps.leasing.models import Lease, RentScheduleItem

from .models import Allocation, Invoice, InvoiceLine, Payment


def _property_of(lease):
    return lease.unit.floor.building.property if lease else None


@transaction.atomic
def create_invoice(*, org, tenant, issue_date, due_date, lines, lease=None, memo="", user=None, vat=True, vat_absorbed=False) -> Invoice:
    """lines: [{description, amount (net, tax-exclusive), account_key}] -> invoice + balanced journal.
    Dr tenant receivable (gross) / Cr revenue (net, by account key) / Cr tax payable.
    vat_absorbed: the line amounts are what the tenant pays; the VAT is worked out on them and paid by the landlord out of them."""
    lines = [l for l in lines if D(l["amount"]) > 0]
    if not lines:
        raise DomainError("An invoice needs at least one line with an amount.")
    if vat:
        ensure_tax_ready(org, issue_date)          # BEFORE the invoice row exists, or the "first invoice" check would see itself
    number = next_number(org, Invoice, "number", "INV", issue_date.year)
    inv = Invoice.objects.create(organization=org, number=number, tenant=tenant, lease=lease, issue_date=issue_date,
                                 due_date=due_date, subtotal=0, total=0, memo=memo)
    subtotal = tax_total = ZERO
    revenue = defaultdict(lambda: ZERO)
    tax_by_acct = defaultdict(lambda: ZERO)
    for l in lines:
        if vat and vat_absorbed:
            net, tax, rate = absorbed_split(org, l["amount"], issue_date)
        else:
            net, tax, rate = price_split(org, l["amount"], issue_date, applicable=vat)  # honours the company's tax-inclusive / exclusive setting
        InvoiceLine.objects.create(invoice=inv, description=l["description"], amount=net, tax_amount=tax,
                                   tax_percent=rate.rate_percent if rate else 0,
                                   account_key=l.get("account_key", "rental_income"))
        revenue[l.get("account_key", "rental_income")] += net
        if tax:
            tax_by_acct[tax_account(org, rate)] += tax
        subtotal += net
        tax_total += tax
    total = subtotal + tax_total
    ctx, dims = rules.unit_context(lease.unit if lease else None)
    if len(revenue) == 1:  # a one-purpose invoice (penalty, utility, parking ...) can have its own posting rule
        ctx["purpose"] = next(iter(revenue))
    comps = [{"role": "receivable", "amount": total, "description": f"{number} {tenant}"}]
    comps += [{"role": "revenue", "amount": v, "account": k, "description": number} for k, v in revenue.items()]
    comps += [{"role": "tax", "amount": v, "account": a, "description": f"Tax {number}"} for a, v in tax_by_acct.items()]
    je = rules.post_event(org, "tenant.invoice", issue_date, comps, ctx=ctx, dims=dims, memo=f"Invoice {number}", user=user,
                          source_type="invoice", source_id=inv.pk, idempotency_key=f"invoice-{inv.pk}")
    Invoice.objects.filter(pk=inv.pk).update(subtotal=subtotal, tax_amount=tax_total, total=total, journal=je)
    inv.refresh_from_db()
    record_audit(user, "invoice.create", inv, number=number, total=str(total))
    return inv


def _open_invoices(org, tenant):
    return Invoice.objects.select_for_update().filter(organization=org, tenant=tenant, kind=Invoice.Kind.INVOICE,
                                                      status=Invoice.Status.OPEN).order_by("due_date", "id")


def _apply(invoice, amount, on=None, **src):
    Allocation.objects.create(invoice=invoice, amount=amount, date=on, **src)
    invoice.amount_paid += amount
    if invoice.amount_paid >= invoice.total:
        invoice.status = Invoice.Status.PAID
    invoice.save(update_fields=["amount_paid", "status"])


def _allocate_payment(payment, invoice=None, on=None):
    left = payment.amount - payment.allocated
    targets = [invoice] if invoice else list(_open_invoices(payment.organization, payment.tenant))
    for inv in targets:
        if left <= 0:
            break
        take = min(left, inv.total - inv.amount_paid)
        if take > 0:
            _apply(inv, take, on=on or payment.date, payment=payment)
            payment.allocated += take
            left -= take
    payment.save(update_fields=["allocated"])


@transaction.atomic
def record_payment(*, org, tenant, amount, method, date, reference="", purpose="rent", lease=None, invoice=None,
                   memo="", user=None, withheld=0) -> Payment:
    """`amount` is the total settled against the tenant's account. If the tenant withheld tax from the rent (and holds a withholding
    certificate), `withheld` of that amount was not paid in cash: it is booked to Withholding tax receivable (a prepaid-tax asset)."""
    amount, withheld = D(amount), D(withheld or 0)
    if amount <= 0:
        raise DomainError("Payment amount must be greater than zero.")
    if withheld < 0 or withheld >= amount:
        raise DomainError("Tax withheld must be zero or more and less than the amount settled.")
    if withheld and purpose != Payment.Purpose.RENT:
        raise DomainError("Tax can only be withheld from rent / invoice payments.")
    if withheld and rules.get_settings(org).wht_mode == "automatic":       # the company's own rate limits what a tenant may withhold
        from apps.accounting.tax import max_tenant_withholding
        limit = max_tenant_withholding(org, amount, date)
        if withheld > limit:
            raise DomainError(f"A tenant may withhold at most {limit} from a payment of {amount} under this company's withholding rate "
                              "(Accounting rules → Tax rates). Check the certificate, or set up the rate.")
    if reference and Payment.objects.filter(organization=org, method=method, reference=reference).exists():
        raise DomainError("A payment with this method and reference already exists (duplicate).")
    if purpose == Payment.Purpose.DEPOSIT and lease is None:
        raise DomainError("A security deposit must be linked to a lease.")
    number = next_number(org, Payment, "number", "RCP", date.year)
    p = Payment.objects.create(organization=org, number=number, tenant=tenant, lease=lease, date=date, amount=amount,
                               withheld=withheld, method=method, reference=reference, purpose=purpose, memo=memo, created_by=user)
    cash = rules.method_account(org, method)
    if withheld > 0:  # companies whose chart predates this account get it created on first use
        ensure_mapped_account(org, "withholding_receivable", "1150", "Withholding tax receivable (prepaid tax)", AccountType.ASSET)
    ctx, dims = rules.unit_context(lease.unit if lease else None)
    if purpose == Payment.Purpose.ADVANCE:
        event, comps = "tenant.advance.received", [{"role": "settlement", "amount": amount, "account": cash}, {"role": "advance", "amount": amount}]
    elif purpose == Payment.Purpose.DEPOSIT:
        event, comps = "tenant.deposit.received", [{"role": "settlement", "amount": amount, "account": cash}, {"role": "deposit", "amount": amount}]
    else:
        event = "tenant.payment"
        comps = [{"role": "settlement", "amount": amount - withheld, "account": cash}, {"role": "withholding", "amount": withheld, "description": f"Withheld by {tenant}"},
                 {"role": "receivable", "amount": amount}]
    je = rules.post_event(org, event, date, comps, ctx=ctx, dims=dims, memo=f"Receipt {number} {tenant}", user=user,
                          source_type="payment", source_id=p.pk, idempotency_key=f"payment-{p.pk}")
    p.journal = je
    p.save(update_fields=["journal"])
    if purpose == Payment.Purpose.DEPOSIT:
        Lease.objects.filter(pk=lease.pk).update(deposit_received=F("deposit_received") + amount)
    elif purpose == Payment.Purpose.ADVANCE:
        apply_advances(org, tenant, date, user)  # used at once against anything already due
    else:
        _allocate_payment(p, invoice)
    record_audit(user, "payment.create", p, number=number, amount=str(amount), withheld=str(withheld))
    return p


@transaction.atomic
def apply_advances(org, tenant, on=None, user=None) -> Decimal:
    """Advance rent is a liability until an invoice exists. Apply it to open invoices (oldest first); each application is posted through the
    'tenant.advance.apply' rule (Dr advance rent received / Cr tenant receivable)."""
    used = ZERO
    for p in Payment.objects.select_for_update().filter(organization=org, tenant=tenant, purpose="advance", voided=False).order_by("date", "id"):
        left = p.amount - p.allocated
        if left <= 0:
            continue
        before = p.allocated
        _allocate_payment(p, on=on or p.date)
        applied = p.allocated - before
        if applied > 0:
            ctx, dims = rules.unit_context(p.lease.unit if p.lease_id else None)
            rules.post_event(org, "tenant.advance.apply", on or p.date, [{"role": "advance", "amount": applied}, {"role": "receivable", "amount": applied}],
                             ctx=ctx, dims=dims, memo=f"Advance {p.number} applied", user=user, source_type="advance_apply", source_id=f"{p.pk}-{before}")
            used += applied
    return used


@transaction.atomic
def apply_unallocated_credit(org, tenant, on=None) -> Decimal:
    """Apply any unallocated rent payments to open invoices (e.g. after a new invoice is generated)."""
    used = ZERO
    for p in Payment.objects.select_for_update().filter(organization=org, tenant=tenant, purpose="rent", voided=False).order_by("date", "id"):
        if p.amount > p.allocated:
            before = p.allocated
            _allocate_payment(p, on=on)
            used += p.allocated - before
    return used


def _invoice_day(org, period_start, as_of, use_run_date):
    """Each period is invoiced on its own start date (so VAT uses that day's rate and the month's report is right), unless the books for
    that day are closed, or the caller asks for the run date."""
    if use_run_date:
        return as_of
    from apps.accounting.models import AccountingPeriod
    if AccountingPeriod.objects.filter(organization=org, start_date__lte=period_start, end_date__gte=period_start, is_closed=True).exists():
        return as_of
    if not AccountingPeriod.objects.filter(organization=org, start_date__lte=period_start, end_date__gte=period_start).exists():
        return as_of
    return period_start


@transaction.atomic
def generate_invoices(org, as_of: date, user=None, use_run_date=False):
    """Billing run. Idempotent: each schedule period is invoiced exactly once. Periods of leases that have since ended are still billed."""
    created = []
    items = (RentScheduleItem.objects.select_for_update().filter(organization=org, invoice__isnull=True,
             lease__status__in=[Lease.Status.ACTIVE, Lease.Status.EXPIRED, Lease.Status.TERMINATED], period_start__lte=as_of)
             .select_related("lease__tenant", "lease__unit__floor__building__property").order_by("period_start", "id"))
    for it in items:
        lease = it.lease
        label = f"{it.period_start:%d %b %Y} – {it.period_end:%d %b %Y}"
        lines = [{"description": f"Rent {label} · unit {lease.unit.code}", "amount": it.rent_amount, "account_key": "rental_income"},
                 {"description": f"Service charge {label}", "amount": it.service_amount, "account_key": "service_charge_income"}]
        if D(it.rent_amount) + D(it.service_amount) <= 0:
            continue
        inv = create_invoice(org=org, tenant=lease.tenant, lease=lease, issue_date=_invoice_day(org, it.period_start, as_of, use_run_date),
                             due_date=it.due_date + timedelta(days=lease.grace_days), lines=lines, user=user,
                             memo=f"Lease {lease.contract_no}", vat=lease.vat_applicable, vat_absorbed=rules.get_settings(org).rent_vat_absorbed)
        it.invoice = inv
        it.save(update_fields=["invoice"])
        created.append(inv)
    for t in {i.tenant for i in created}:
        apply_unallocated_credit(org, t, as_of)
        apply_advances(org, t, as_of, user)
    return created


@transaction.atomic
def create_credit_note(invoice: Invoice, amount, reason, date, user=None) -> Invoice:
    org = invoice.organization
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    amount = D(amount)
    if invoice.kind != Invoice.Kind.INVOICE:
        raise DomainError("Credit notes can only be issued against invoices.")
    if not reason.strip():
        raise DomainError("A reason is required.")
    if amount <= 0 or amount > invoice.total - invoice.amount_paid:
        raise DomainError("Credit amount must be positive and not exceed the invoice's outstanding balance.")
    number = next_number(org, Invoice, "number", "CN", date.year)
    ratio = amount / invoice.total
    cn = Invoice.objects.create(organization=org, number=number, kind=Invoice.Kind.CREDIT_NOTE, tenant=invoice.tenant,
                                lease=invoice.lease, original_invoice=invoice, issue_date=date, due_date=date,
                                subtotal=0, total=0, memo=reason, status=Invoice.Status.PAID)
    comps, sub, tax_total = [], ZERO, ZERO
    lines = list(invoice.lines.all())
    # the tax goes back to the account the invoice used (its rate's account), not a fixed one
    credit_tax_acct = tax_account(org, tax_rate_for(org, invoice.issue_date))
    for idx, l in enumerate(lines):
        net, tax = D(l.amount * ratio), D(l.tax_amount * ratio)
        if idx == len(lines) - 1:  # last line absorbs rounding so the note equals the requested amount
            tax = amount - sub - net - tax_total
        InvoiceLine.objects.create(invoice=cn, description=f"Credit: {l.description}", amount=net, tax_amount=tax,
                                   tax_percent=l.tax_percent, account_key=l.account_key)
        sub, tax_total = sub + net, tax_total + tax
        if net:
            comps.append({"role": "revenue", "amount": net, "account": l.account_key, "description": number})
        if tax:
            comps.append({"role": "tax", "amount": tax, "account": credit_tax_acct, "description": number})
    total = sub + tax_total
    comps.append({"role": "receivable", "amount": total})
    ctx, dims = rules.unit_context(invoice.lease.unit if invoice.lease_id else None)
    je = rules.post_event(org, "tenant.credit_note", date, comps, ctx=ctx, dims=dims, memo=f"Credit note {number}", user=user,
                          source_type="credit_note", source_id=cn.pk, idempotency_key=f"credit-note-{cn.pk}")
    Invoice.objects.filter(pk=cn.pk).update(subtotal=sub, tax_amount=tax_total, total=total, journal=je)
    cn.refresh_from_db()
    _apply(invoice, total, on=date, credit_note=cn)
    record_audit(user, "credit_note.create", cn, number=number, against=invoice.number)
    return cn


@transaction.atomic
def settle_deposit(lease: Lease, refund, apply_to_arrears, deduction_income, date, user=None, refund_method=""):
    """Settle a security deposit: refund + arrears applied + deductions must equal the held balance.
    The deposit is a liability until applied, refunded or recognised."""
    org = lease.organization
    lease = Lease.objects.select_for_update().get(pk=lease.pk)
    refund, arrears, ded = D(refund), D(apply_to_arrears), D(deduction_income)
    held = lease.deposit_received - lease.deposit_settled
    if held <= 0:
        raise DomainError("No security deposit is held for this lease.")
    if min(refund, arrears, ded) < 0:
        raise DomainError("Refund, arrears and deductions cannot be negative.")
    if refund + arrears + ded != held:
        raise DomainError(f"Refund + arrears + deductions must equal the held deposit ({held}).")
    open_balance = D(sum((i.total - i.amount_paid for i in _open_invoices(org, lease.tenant)), ZERO))
    if arrears > open_balance:
        raise DomainError(f"Only {open_balance} is owed by this tenant; the amount applied to arrears cannot be higher. Refund the rest or record it as a deduction.")
    ctx, dims = rules.unit_context(lease.unit)
    rules.post_event(org, "tenant.deposit.settlement", date,
                     [{"role": "held", "amount": held}, {"role": "refund", "amount": refund, **({"account": rules.method_account(org, refund_method), "override": True} if refund_method else {})}, {"role": "arrears", "amount": arrears}, {"role": "deduction", "amount": ded}],
                     ctx=ctx, dims=dims, memo=f"Deposit settlement {lease.contract_no}", user=user, source_type="deposit_settlement", source_id=lease.pk,
                     idempotency_key=f"deposit-settle-{lease.pk}-{lease.deposit_received}-{lease.deposit_settled}")
    lease.deposit_settled += held
    lease.save(update_fields=["deposit_settled"])
    if arrears:  # apply to oldest open invoices
        left = arrears
        for inv in _open_invoices(org, lease.tenant):
            take = min(left, inv.total - inv.amount_paid)
            if take > 0:
                _apply(inv, take, on=date)
                left -= take
            if left <= 0:
                break
    record_audit(user, "deposit.settle", lease, refund=str(refund), arrears=str(arrears), deductions=str(ded))
    return lease


def _need_reason(reason, what):
    if not (reason or "").strip():
        raise DomainError(f"A reason is required to void {what}.")
    return reason.strip()[:300]


@transaction.atomic
def void_invoice(invoice, reason, on=None, user=None):
    """Cancel an invoice that nothing has been applied to: the journal is reversed, the invoice is marked void (kept for the record) and its rent
    period becomes billable again. An invoice with payments or credit notes is corrected the other way round: reverse the receipt first, or credit it."""
    from .models import Penalty
    inv = Invoice.objects.select_for_update().get(pk=invoice.pk)
    reason = _need_reason(reason, "an invoice")
    if inv.kind != Invoice.Kind.INVOICE:
        raise DomainError("A credit note cannot be voided.")
    if inv.status == Invoice.Status.VOID:
        raise DomainError("This invoice is already void.")
    if inv.allocations.exists() or inv.amount_paid > 0:
        raise DomainError("Payments or credits have been applied to this invoice. Void the receipt first, or issue a credit note for the invoice.")
    if Invoice.objects.filter(original_invoice=inv).exists():
        raise DomainError("A credit note was issued against this invoice, so it cannot be voided.")
    if Penalty.objects.filter(invoice=inv, waived=False).exists():
        raise DomainError("Late-payment penalties were charged on this invoice. Waive them first.")
    if Penalty.objects.filter(penalty_invoice=inv).exists():
        raise DomainError("This is a penalty invoice. Waive the penalty instead of voiding the invoice.")
    if inv.journal_id:
        acc.reverse_entry(inv.journal, user, date=on, memo=f"Void {inv.number}: {reason}")
    Invoice.objects.filter(pk=inv.pk).update(status=Invoice.Status.VOID, void_reason=reason)
    RentScheduleItem.objects.filter(invoice=inv).update(invoice=None)
    record_audit(user, "invoice.void", inv, reason=reason)
    inv.refresh_from_db()
    return inv


@transaction.atomic
def void_payment(payment, reason, on=None, user=None):
    """Cancel a recorded receipt: its journal is reversed, what it was applied to becomes unpaid again, and the receipt is kept as void.
    A security deposit that has already been settled, and advance rent already used, cannot be voided until that is undone."""
    p = Payment.objects.select_for_update().select_related("lease").get(pk=payment.pk)
    reason = _need_reason(reason, "a receipt")
    if p.voided:
        raise DomainError("This receipt is already void.")
    allocs = list(p.allocations.select_related("invoice"))
    if p.purpose == Payment.Purpose.ADVANCE and allocs:
        raise DomainError("This advance has already been applied to invoices; it cannot be voided.")
    if p.purpose == Payment.Purpose.DEPOSIT:
        lease = Lease.objects.select_for_update().get(pk=p.lease_id)
        if lease.deposit_settled > 0 or lease.deposit_received - p.amount < 0:
            raise DomainError("A deposit that has been settled (or partly settled) cannot be voided.")
    if p.journal_id:
        acc.reverse_entry(p.journal, user, date=on, memo=f"Void {p.number}: {reason}")
    for al in allocs:
        inv = Invoice.objects.select_for_update().get(pk=al.invoice_id)
        inv.amount_paid -= al.amount
        inv.status = Invoice.Status.OPEN
        inv.save(update_fields=["amount_paid", "status"])
        al.delete()
    if p.purpose == Payment.Purpose.DEPOSIT:
        Lease.objects.filter(pk=p.lease_id).update(deposit_received=F("deposit_received") - p.amount)
    Payment.objects.filter(pk=p.pk).update(voided=True, void_reason=reason, allocated=0)
    record_audit(user, "payment.void", p, reason=reason)
    p.refresh_from_db()
    return p


def tenant_statement(org, tenant, start=None, end=None):
    """The tenant's account, equal to his balance in the receivable ledger: invoices (debit); credit notes, rent receipts, advances applied and
    deposits applied to arrears (credit)."""
    rows = []
    for i in Invoice.objects.filter(organization=org, tenant=tenant).exclude(status=Invoice.Status.VOID):
        credit = i.kind == Invoice.Kind.CREDIT_NOTE
        rows.append({"date": i.issue_date, "type": "Credit note" if credit else "Invoice", "ref": i.number,
                     "debit": ZERO if credit else i.total, "credit": i.total if credit else ZERO, "memo": i.memo,
                     "net": i.subtotal, "tax": i.tax_amount})
    for p in Payment.objects.filter(organization=org, tenant=tenant, purpose="rent", voided=False):
        rows.append({"date": p.date, "type": "Payment", "ref": p.number, "debit": ZERO, "credit": p.amount,
                     "memo": f"{p.get_method_display()} {p.reference}".strip(), "net": ZERO, "tax": ZERO})
    allocs = Allocation.objects.filter(invoice__organization=org, invoice__tenant=tenant, credit_note__isnull=True).select_related("payment", "invoice")
    for al in allocs:
        if al.payment_id and al.payment.purpose == "rent":
            continue                                            # already shown as the receipt itself
        kind = "Advance applied" if al.payment_id else "Deposit applied to arrears"
        rows.append({"date": al.date or al.invoice.issue_date, "type": kind, "ref": al.payment.number if al.payment_id else al.invoice.number,
                     "debit": ZERO, "credit": al.amount, "memo": f"to {al.invoice.number}", "net": ZERO, "tax": ZERO})
    rows.sort(key=lambda r: (r["date"], r["ref"]))
    bal, opening, out = ZERO, ZERO, []
    for r in rows:
        bal += r["debit"] - r["credit"]
        r = {**r, "balance": bal}
        if start and r["date"] < start:
            opening = bal
            continue
        if end and r["date"] > end:
            continue
        out.append(r)
    return {"tenant": str(tenant), "opening_balance": opening, "rows": out, "closing_balance": out[-1]["balance"] if out else opening}


BUCKETS = ["current", "1_30", "31_60", "61_90", "over_90"]


def aging(org, as_of: date):
    """Receivable aging by tenant (days past due date), AS OF the given date: only invoices issued by then, less what was settled by then."""
    per = {}
    invoices = Invoice.objects.filter(organization=org, kind="invoice", issue_date__lte=as_of).exclude(status=Invoice.Status.VOID).select_related("tenant").prefetch_related("allocations")
    for i in invoices:
        settled = sum((al.amount for al in i.allocations.all() if al.date is None or al.date <= as_of), ZERO)
        bal = i.total - settled
        if bal <= 0:
            continue
        days = (as_of - i.due_date).days
        b = "current" if days <= 0 else "1_30" if days <= 30 else "31_60" if days <= 60 else "61_90" if days <= 90 else "over_90"
        row = per.setdefault(i.tenant_id, {"tenant_id": i.tenant_id, "tenant": str(i.tenant), **{k: ZERO for k in BUCKETS}, "total": ZERO})
        row[b] += bal
        row["total"] += bal
    totals = {k: sum((r[k] for r in per.values()), ZERO) for k in BUCKETS + ["total"]}
    return {"as_of": as_of, "rows": sorted(per.values(), key=lambda r: -r["total"]), "totals": totals}


def receivables_summary(org, as_of: date):
    open_ = Invoice.objects.filter(organization=org, kind="invoice", status="open")
    outstanding = open_.aggregate(s=Sum(F("total") - F("amount_paid")))["s"] or 0
    overdue = open_.filter(due_date__lt=as_of).aggregate(s=Sum(F("total") - F("amount_paid")))["s"] or 0
    return {"outstanding": D(outstanding), "overdue": D(overdue), "open_invoices": open_.count()}


# ---------------------------------------------------------------- late-payment penalties
def _policy(org, as_of):
    from django.db.models import Q
    from .models import PenaltyPolicy
    return (PenaltyPolicy.objects.filter(organization=org, is_active=True, effective_from__lte=as_of)
            .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=as_of)).order_by("-effective_from").first())


@transaction.atomic
def assess_penalties(org, as_of, user=None):
    """Charge configured late fees on overdue invoices. One penalty per invoice per elapsed period (idempotent), capped if the policy says so.
    The fee is a % of the invoice's unpaid balance at assessment time. Penalty invoices themselves never attract penalties."""
    from .models import Penalty
    policy = _policy(org, as_of)
    if policy is None:
        return {"policy": None, "invoices": [], "penalties": 0}
    penalised_invoice_ids = set(Penalty.objects.filter(organization=org).values_list("penalty_invoice_id", flat=True))
    per_tenant = defaultdict(list)
    for inv in (Invoice.objects.select_for_update().filter(organization=org, kind="invoice", status="open", due_date__lt=as_of)
                .select_related("tenant", "lease").order_by("due_date", "id")):
        if inv.id in penalised_invoice_ids:
            continue
        late = (as_of - inv.due_date).days - policy.grace_days
        if late <= 0:
            continue
        periods = late // policy.period_days + 1
        done = set(inv.penalties.values_list("period_index", flat=True))
        charged = D(inv.penalties.filter(waived=False).aggregate(s=Sum("amount"))["s"])
        cap = D(inv.total * policy.cap_percent / 100) if policy.cap_percent is not None else None
        for k in range(1, periods + 1):
            if k in done:
                continue
            amt = D(inv.balance * policy.percent_per_period / 100)
            if cap is not None:
                amt = min(amt, cap - charged)
            if amt <= 0:
                continue
            charged += amt
            per_tenant[inv.tenant_id].append((inv, k, amt))
    made = []
    count = 0
    by_lease = defaultdict(list)
    for tenant_id, items in per_tenant.items():                   # one penalty invoice per tenant AND lease, so unit / building reports stay right
        for it in items:
            by_lease[(tenant_id, it[0].lease_id)].append(it)
    for (tenant_id, _lease_id), items in by_lease.items():
        tenant = items[0][0].tenant
        lease = items[0][0].lease
        lines = [{"description": f"Late payment penalty on {inv.number} (period {k})", "amount": amt, "account_key": "penalty_income"}
                 for inv, k, amt in items]
        pinv = create_invoice(org=org, tenant=tenant, lease=lease, issue_date=as_of, due_date=as_of + timedelta(days=15), lines=lines,
                              vat=policy.vat_applicable, memo="Late payment penalties", user=user)
        tax_by_desc = {l.description: l.tax_amount for l in pinv.lines.all()}
        for (inv, k, amt), line in zip(items, pinv.lines.order_by("id")):
            Penalty.objects.create(organization=org, invoice=inv, period_index=k, amount=line.amount, tax_amount=line.tax_amount, penalty_invoice=pinv)   # net + tax = what the invoice line really is, also when prices include tax
            count += 1
        made.append(pinv.number)
    return {"policy": policy.name, "invoices": made, "penalties": count}


@transaction.atomic
def waive_penalty(penalty, reason, user=None, on=None):
    from .models import Penalty
    penalty = Penalty.objects.select_for_update().select_related("penalty_invoice").get(pk=penalty.pk)
    if penalty.waived:
        raise DomainError("This penalty is already waived.")
    if not (reason or "").strip():
        raise DomainError("A reason is required to waive a penalty.")
    pi = penalty.penalty_invoice
    if pi.total - pi.amount_paid < penalty.amount + penalty.tax_amount:
        raise DomainError("This penalty has already been paid (fully or partly) and cannot be waived. Refund or credit it through the tenant's account instead.")
    create_credit_note(penalty.penalty_invoice, penalty.amount + penalty.tax_amount, f"Penalty waived: {reason.strip()}",
                       on or date.today(), user)
    penalty.waived, penalty.waive_reason = True, reason.strip()
    penalty.save(update_fields=["waived", "waive_reason"])
    record_audit(user, "penalty.waive", penalty, reason=reason)
    return penalty


def tenant_withholding_summary(org):
    """Tax withheld by tenants: total certificates received and the prepaid-tax balance still on the books."""
    from django.db.models import Sum
    from .models import Payment
    total = D(Payment.objects.filter(organization=org, voided=False).aggregate(s=Sum("withheld"))["s"])
    row = None
    from apps.accounting.models import AccountMapping
    m = AccountMapping.objects.filter(organization=org, key="withholding_receivable").select_related("account").first()
    if m:
        row = next((r for r in acc.trial_balance(org)["rows"] if r["account_id"] == m.account_id), None)
    return {"total_withheld": total, "balance": D(row["debit"] - row["credit"]) if row else ZERO}
