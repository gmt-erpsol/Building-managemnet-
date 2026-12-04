"""Accounting engine: the only code that creates, posts and reverses journals."""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.core.models import Organization, record_audit

from .models import (Account, AccountingError, AccountingPeriod, AccountMapping, AccountType, JournalEntry,
                     JournalLine)

TWO = Decimal("0.01")
ZERO = Decimal("0.00")


def D(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(TWO, rounding=ROUND_HALF_UP)   # one rounding rule everywhere: half up (as payroll and invoices)


def _account(org, ref) -> Account:
    if isinstance(ref, Account):
        return ref
    try:
        return Account.objects.get(organization=org, code=ref)
    except Account.DoesNotExist:
        raise AccountingError(f"Unknown account '{ref}'.")


def mapped_account(org, key) -> Account:
    """Resolve a configurable posting account by key (e.g. 'tenant_receivable')."""
    try:
        return AccountMapping.objects.select_related("account").get(organization=org, key=key).account
    except AccountMapping.DoesNotExist:
        raise AccountingError(f"Account mapping '{key}' is not configured.")


@transaction.atomic
def create_journal(*, organization, date, lines, memo="", user=None, source_type="", source_id="",
                   idempotency_key=None, post=True, rule=None, trace=None) -> JournalEntry:
    """lines: iterable of dicts {account, debit, credit, description?, cost_center?, property?}.
    With an idempotency_key, repeating the call returns the existing entry (safe for retries/jobs)."""
    if idempotency_key:
        existing = JournalEntry.objects.filter(organization=organization, idempotency_key=idempotency_key).first()
        if existing:
            return existing
    entry = JournalEntry.objects.create(
        organization=organization, date=date, memo=memo, source_type=source_type, source_id=str(source_id or ""),
        idempotency_key=idempotency_key, created_by=user,
        rule_id=getattr(rule, "pk", None), rule_version=getattr(rule, "version", None), posting_trace=trace or {})
    for ln in lines:
        acct = _account(organization, ln["account"])
        if acct.organization_id != organization.id:
            raise AccountingError("Account belongs to another organization.")
        JournalLine.objects.create(
            entry=entry, account=acct, debit=D(ln.get("debit")), credit=D(ln.get("credit")),
            description=ln.get("description", ""), cost_center=ln.get("cost_center"), property=ln.get("property"),
            building=ln.get("building"), floor=ln.get("floor"))
    if post:
        post_entry(entry, user)
        entry.refresh_from_db()
    return entry


@transaction.atomic
def update_draft_journal(entry: JournalEntry, *, date, memo, lines, user=None) -> JournalEntry:
    """A hand-written journal can be changed while it is a draft (nothing is in the books yet). Once posted it can only be reversed."""
    if entry.status != JournalEntry.Status.DRAFT or entry.source_type not in ("", "manual"):
        raise AccountingError("Only a draft journal that was typed by hand can be edited. A posted journal can only be reversed.")
    org = entry.organization
    prepared = []
    for ln in lines:
        acct = _account(org, ln["account"])
        if acct.organization_id != org.id:
            raise AccountingError("Account belongs to another organization.")
        prepared.append((acct, ln))
    entry.date, entry.memo = date, memo
    entry.save(update_fields=["date", "memo"])
    entry.lines.all().delete()
    for acct, ln in prepared:
        JournalLine.objects.create(entry=entry, account=acct, debit=D(ln.get("debit")), credit=D(ln.get("credit")), description=ln.get("description", ""),
                                   cost_center=ln.get("cost_center"), property=ln.get("property"), building=ln.get("building"), floor=ln.get("floor"))
    record_audit(user, "journal.update", entry)
    return entry


def _open_period(org, date):
    period = AccountingPeriod.objects.filter(organization=org, start_date__lte=date, end_date__gte=date).first()
    if period is None:
        raise AccountingError(f"No accounting period covers {date}.")
    if period.is_closed or period.fiscal_year.is_closed:
        raise AccountingError(f"Accounting period {period.name} is closed.")
    return period


@transaction.atomic
def post_entry(entry: JournalEntry, user=None) -> JournalEntry:
    # Serialize posting per organization so numbering is gap-free and race-free.
    org = Organization.objects.select_for_update().get(pk=entry.organization_id)
    entry = JournalEntry.objects.get(pk=entry.pk)
    if entry.status != JournalEntry.Status.DRAFT:
        raise AccountingError("Only draft journals can be posted.")
    lines = list(entry.lines.select_related("account"))
    if len(lines) < 2:
        raise AccountingError("A journal needs at least two lines.")
    for ln in lines:
        a = ln.account
        if a.organization_id != entry.organization_id:
            raise AccountingError("Account belongs to another organization.")
        if not a.is_postable or not a.is_active:
            raise AccountingError(f"Account {a.code} cannot be posted to.")
    debit = sum((ln.debit for ln in lines), ZERO)
    credit = sum((ln.credit for ln in lines), ZERO)
    if debit != credit:
        raise AccountingError(f"Journal is not balanced: debits {debit} != credits {credit}.")
    if debit <= 0:
        raise AccountingError("Journal total must be greater than zero.")
    _open_period(org, entry.date)
    seq = JournalEntry.objects.filter(organization=org, number__isnull=False).count() + 1
    entry.number = f"JV-{entry.date.year}-{seq:06d}"
    entry.status = JournalEntry.Status.POSTED
    entry.posted_by = user if getattr(user, "pk", None) else None
    entry.posted_at = timezone.now()
    entry.save()
    record_audit(user, "journal.post", entry, organization=org, number=entry.number, total=str(debit))
    return entry


@transaction.atomic
def reverse_entry(entry: JournalEntry, user=None, date=None, memo="") -> JournalEntry:
    org = Organization.objects.select_for_update().get(pk=entry.organization_id)
    entry = JournalEntry.objects.get(pk=entry.pk)
    if entry.status != JournalEntry.Status.POSTED:
        raise AccountingError("Only posted, not-yet-reversed journals can be reversed.")
    rev_date = date or timezone.localdate()
    lines = [{"account": ln.account, "debit": ln.credit, "credit": ln.debit, "description": f"Reversal: {ln.description}",
              "cost_center": ln.cost_center, "property": ln.property, "building": ln.building, "floor": ln.floor}
             for ln in entry.lines.select_related("account")]
    rev = JournalEntry.objects.create(
        organization=org, date=rev_date, memo=memo or f"Reversal of {entry.number}", reversal_of=entry,
        source_type="reversal", source_id=str(entry.pk), created_by=user,
        posting_trace={"reversal_of": entry.number, "original_rule": entry.rule_id, "original_rule_version": entry.rule_version})
    for ln in lines:
        JournalLine.objects.create(entry=rev, **ln)
    post_entry(rev, user)
    JournalEntry.objects.filter(pk=entry.pk).update(status=JournalEntry.Status.REVERSED)  # sanctioned status flip
    record_audit(user, "journal.reverse", entry, organization=org, reversal=rev.number)
    rev.refresh_from_db()
    return rev


# ---- reports (derived only from posted ledger lines) -------------------------------------------------

LEDGER_STATUSES = (JournalEntry.Status.POSTED, JournalEntry.Status.REVERSED)


def _balances(org, *, start=None, end=None, property_id=None, types=None, building_id=None):
    qs = JournalLine.objects.filter(entry__organization=org, entry__status__in=LEDGER_STATUSES)
    if start:
        qs = qs.filter(entry__date__gte=start)
    if end:
        qs = qs.filter(entry__date__lte=end)
    if property_id:
        qs = qs.filter(property_id=property_id)
    if building_id:
        qs = qs.filter(building_id=building_id)
    if types:
        qs = qs.filter(account__type__in=types)
    return (qs.values("account__id", "account__code", "account__name", "account__type")
            .annotate(debit=Sum("debit"), credit=Sum("credit")).order_by("account__code"))


def trial_balance(org, as_of=None, property_id=None, building_id=None):
    rows, td, tc = [], ZERO, ZERO
    for r in _balances(org, end=as_of, property_id=property_id, building_id=building_id):
        d, c = D(r["debit"]), D(r["credit"])
        rows.append({"account_id": r["account__id"], "code": r["account__code"], "name": r["account__name"],
                     "type": r["account__type"], "debit": d, "credit": c})
        td += d
        tc += c
    return {"as_of": as_of, "rows": rows, "total_debit": td, "total_credit": tc, "balanced": td == tc}


def _net(row, positive_side):
    d, c = D(row["debit"]), D(row["credit"])
    return d - c if positive_side == "debit" else c - d


def income_statement(org, start, end, property_id=None, building_id=None):
    revenue, expense = [], []
    for r in _balances(org, start=start, end=end, property_id=property_id, building_id=building_id,
                       types=[AccountType.REVENUE, AccountType.EXPENSE]):
        item = {"code": r["account__code"], "name": r["account__name"]}
        if r["account__type"] == AccountType.REVENUE:
            revenue.append({**item, "amount": _net(r, "credit")})
        else:
            expense.append({**item, "amount": _net(r, "debit")})
    tr = sum((i["amount"] for i in revenue), ZERO)
    te = sum((i["amount"] for i in expense), ZERO)
    return {"start": start, "end": end, "revenue": revenue, "expenses": expense,
            "total_revenue": tr, "total_expenses": te, "net_income": tr - te}


def balance_sheet(org, as_of, property_id=None):
    sections = {AccountType.ASSET: [], AccountType.LIABILITY: [], AccountType.EQUITY: []}
    for r in _balances(org, end=as_of, property_id=property_id,
                       types=list(sections) ):
        side = "debit" if r["account__type"] == AccountType.ASSET else "credit"
        sections[r["account__type"]].append({"code": r["account__code"], "name": r["account__name"],
                                              "amount": _net(r, side)})
    income = income_statement(org, None, as_of, property_id)["net_income"]  # cumulative current earnings
    ta = sum((i["amount"] for i in sections[AccountType.ASSET]), ZERO)
    tl = sum((i["amount"] for i in sections[AccountType.LIABILITY]), ZERO)
    te = sum((i["amount"] for i in sections[AccountType.EQUITY]), ZERO) + income
    return {"as_of": as_of, "assets": sections[AccountType.ASSET], "liabilities": sections[AccountType.LIABILITY],
            "equity": sections[AccountType.EQUITY], "current_earnings": income,
            "total_assets": ta, "total_liabilities": tl, "total_equity": te,
            "balanced": ta == tl + te}


def monthly_pl(org, year):
    """Revenue and expenses per month for a calendar year (ledger-derived)."""
    from django.db.models.functions import TruncMonth
    months = {m: {"month": m, "revenue": ZERO, "expenses": ZERO} for m in range(1, 13)}
    qs = (JournalLine.objects.filter(entry__organization=org, entry__status__in=LEDGER_STATUSES,
                                     entry__date__year=year,
                                     account__type__in=[AccountType.REVENUE, AccountType.EXPENSE])
          .annotate(m=TruncMonth("entry__date")).values("m", "account__type")
          .annotate(debit=Sum("debit"), credit=Sum("credit")))
    for r in qs:
        slot = months[r["m"].month]
        if r["account__type"] == AccountType.REVENUE:
            slot["revenue"] += D(r["credit"]) - D(r["debit"])
        else:
            slot["expenses"] += D(r["debit"]) - D(r["credit"])
    return [months[m] for m in range(1, 13)]


def cash_position(org, as_of=None):
    total = ZERO
    for key in ("cash", "bank"):
        try:
            acct = mapped_account(org, key)
        except AccountingError:
            continue
        row = next((r for r in _balances(org, end=as_of) if r["account__id"] == acct.id), None)
        if row:
            total += D(row["debit"]) - D(row["credit"])
    return total
