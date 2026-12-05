"""Accounting engine: the only code that creates, posts and reverses journals."""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.core.exceptions import DomainError
from apps.core.models import Organization, record_audit

from .models import (Account, AccountingError, AccountingPeriod, AccountMapping, AccountType, FiscalYear, JournalEntry,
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


def _not_closing(qs):
    """Year-end closing entries (and their reversals) move profit into retained earnings; they are not income or expense of any period."""
    return qs.exclude(entry__source_type="year_end").exclude(entry__reversal_of__source_type="year_end")


def _balances(org, *, start=None, end=None, property_id=None, types=None, building_id=None, exclude_closing=False):
    qs = JournalLine.objects.filter(entry__organization=org, entry__status__in=LEDGER_STATUSES)
    if exclude_closing:
        qs = _not_closing(qs)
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
    for r in _balances(org, start=start, end=end, property_id=property_id, building_id=building_id, exclude_closing=True,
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


def _closed_through(org, as_of):
    """The last day covered by a year-end closing entry that is in force on `as_of` (or None)."""
    e = JournalEntry.objects.filter(organization=org, source_type="year_end", status=JournalEntry.Status.POSTED, date__lte=as_of).order_by("-date").first()
    return e.date if e else None


def balance_sheet(org, as_of, property_id=None):
    sections = {AccountType.ASSET: [], AccountType.LIABILITY: [], AccountType.EQUITY: []}
    for r in _balances(org, end=as_of, property_id=property_id,
                       types=list(sections) ):
        side = "debit" if r["account__type"] == AccountType.ASSET else "credit"
        sections[r["account__type"]].append({"code": r["account__code"], "name": r["account__name"],
                                              "amount": _net(r, side)})
    # Current earnings: profit of the open year(s) only. Years that were closed with a closing entry are already in retained earnings.
    closed_through = _closed_through(org, as_of)
    income = income_statement(org, closed_through + timedelta(days=1) if closed_through else None, as_of, property_id)["net_income"]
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
    qs = (_not_closing(JournalLine.objects.filter(entry__organization=org, entry__status__in=LEDGER_STATUSES,
                                     entry__date__year=year,
                                     account__type__in=[AccountType.REVENUE, AccountType.EXPENSE]))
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


# ---- year-end closing ---------------------------------------------------------------------------------

@transaction.atomic
def close_fiscal_year(fy: FiscalYear, user=None) -> FiscalYear:
    """Close a fiscal year: refuse while drafts are unposted; post one closing journal on the last day (every revenue and expense account
    to zero, the profit or loss to Retained earnings); then lock the year and its periods. Reports ignore the closing journal for income and
    expenses, and the balance sheet shows retained earnings instead of 'current earnings' for the closed year."""
    org = Organization.objects.select_for_update().get(pk=fy.organization_id)
    fy = FiscalYear.objects.select_for_update().get(pk=fy.pk)
    if fy.is_closed:
        raise AccountingError("This fiscal year is already closed.")
    drafts = JournalEntry.objects.filter(organization=org, status=JournalEntry.Status.DRAFT, date__gte=fy.start_date, date__lte=fy.end_date).count()
    if drafts:
        raise AccountingError(f"{drafts} draft journal(s) dated in this year are not posted. Post or delete them before closing the year.")
    earlier = FiscalYear.objects.filter(organization=org, end_date__lt=fy.start_date, is_closed=False).order_by("end_date").first()
    if earlier is not None:
        raise AccountingError(f"Close {earlier.name} first: years are closed in order.")
    from . import rules
    re_acct = rules._acct(org, "retained_earnings")
    lines, net = [], ZERO
    for r in _balances(org, start=fy.start_date, end=fy.end_date, types=[AccountType.REVENUE, AccountType.EXPENSE], exclude_closing=True):
        d, c = D(r["debit"]), D(r["credit"])
        if d == c:
            continue
        acct = Account.objects.get(pk=r["account__id"])
        if r["account__type"] == AccountType.REVENUE:        # credit balance -> debit it to zero
            lines.append({"account": acct, "debit": c - d, "credit": ZERO, "description": f"Close {fy.name}"})
            net += c - d
        else:                                                # debit balance -> credit it to zero
            lines.append({"account": acct, "debit": ZERO, "credit": d - c, "description": f"Close {fy.name}"})
            net -= d - c
    entry = None
    if lines:
        lines.append({"account": re_acct, "debit": ZERO if net >= 0 else -net, "credit": net if net > 0 else ZERO,
                      "description": f"Profit/loss of {fy.name} to retained earnings"})
        entry = create_journal(organization=org, date=fy.end_date, lines=lines, memo=f"Year-end closing {fy.name}", user=user, source_type="year_end",
                               source_id=str(fy.pk), idempotency_key=f"yearend-{org.pk}-{fy.pk}-{JournalEntry.objects.filter(organization=org, source_type='year_end', source_id=str(fy.pk)).count()}")
    AccountingPeriod.objects.filter(fiscal_year=fy).update(is_closed=True)
    FiscalYear.objects.filter(pk=fy.pk).update(is_closed=True)
    record_audit(user, "fiscal_year.close", fy, organization=org, result=str(net), journal=entry.number if entry else "")
    fy.refresh_from_db()
    return fy


@transaction.atomic
def reopen_fiscal_year(fy: FiscalYear, reason, user=None) -> FiscalYear:
    """Reopen a closed year: its closing journal is reversed (so the year's profit is current earnings again). A reason is required.
    A later year that is already closed must be reopened first."""
    org = Organization.objects.select_for_update().get(pk=fy.organization_id)
    fy = FiscalYear.objects.select_for_update().get(pk=fy.pk)
    if not fy.is_closed:
        raise AccountingError("This fiscal year is not closed.")
    if not (reason or "").strip():
        raise AccountingError("A reason is required to reopen a closed year.")
    later = FiscalYear.objects.filter(organization=org, start_date__gt=fy.end_date, is_closed=True).order_by("start_date").first()
    if later is not None:
        raise AccountingError(f"{later.name} is closed and comes after this year. Reopen {later.name} first.")
    FiscalYear.objects.filter(pk=fy.pk).update(is_closed=False)             # the reversal is posted into the (now open) last period
    last = AccountingPeriod.objects.filter(fiscal_year=fy).order_by("-end_date").first()
    if last is not None:
        AccountingPeriod.objects.filter(pk=last.pk).update(is_closed=False)
    entry = JournalEntry.objects.filter(organization=org, source_type="year_end", source_id=str(fy.pk), status=JournalEntry.Status.POSTED).first()
    if entry is not None:
        reverse_entry(entry, user, date=fy.end_date, memo=f"Reopen {fy.name}: {reason.strip()}")
    # the year's other periods stay locked (the finance manager unlocks the month he needs to correct); the last period stays open for the correction
    record_audit(user, "fiscal_year.reopen", fy, organization=org, reason=reason.strip())
    fy.refresh_from_db()
    return fy


# ---------------------------------------------------------------- bank reconciliation (per bank account)
def _bank_lines(ba, upto):
    """Posted ledger lines on the bank account's ledger account up to a date, with the cleared flag. Debit = money in."""
    from .models import JournalLine
    return JournalLine.objects.filter(account=ba.account, entry__organization=ba.organization, entry__status__in=["posted", "reversed"], entry__date__lte=upto).select_related("entry").order_by("entry__date", "id")


def reconcile_state(ba, upto):
    """What the screen shows: the cleared balance so far, the book balance, and the lines the bank has not cleared yet."""
    from .models import BankReconciliation, ClearedLine
    cleared_ids = set(ClearedLine.objects.filter(line__account=ba.account, reconciliation__bank_account=ba).values_list("line_id", flat=True))
    other_ids = set(ClearedLine.objects.filter(line__account=ba.account).exclude(reconciliation__bank_account=ba).values_list("line_id", flat=True))   # shared ledger account: cleared by another bank account
    rows, cleared_bal, book_bal = [], Decimal("0"), Decimal("0")
    for ln in _bank_lines(ba, upto):
        net = ln.debit - ln.credit
        book_bal += net
        if ln.id in cleared_ids:
            cleared_bal += net
        elif ln.id not in other_ids:
            rows.append({"id": ln.id, "date": str(ln.entry.date), "number": ln.entry.number or "", "memo": ln.description or ln.entry.memo, "in": ln.debit, "out": ln.credit})
    last = BankReconciliation.objects.filter(bank_account=ba).first()
    return {"bank_account": ba.id, "name": ba.name, "date": str(upto), "book_balance": book_bal, "cleared_balance": cleared_bal, "uncleared": rows,
            "last": {"id": last.id, "statement_date": str(last.statement_date), "statement_balance": last.statement_balance} if last else None}


@transaction.atomic
def reconcile_complete(ba, upto, statement_balance, line_ids, note, user):
    """Mark the chosen lines as cleared. It is only accepted when cleared balance plus the chosen lines equals the statement balance, so a saved reconciliation always balances."""
    from .models import BankReconciliation, ClearedLine
    st = reconcile_state(ba, upto)
    allowed = {r["id"]: r for r in st["uncleared"]}
    chosen = [allowed[i] for i in line_ids if i in allowed]
    if len(chosen) != len(set(line_ids)):
        raise DomainError("Some chosen lines are not open for this account and date. Reload and try again.")
    if not chosen:
        raise DomainError("Tick at least one line the bank has cleared.")
    net = sum((r["in"] - r["out"] for r in chosen), Decimal("0"))
    diff = Decimal(statement_balance) - (st["cleared_balance"] + net)
    if diff != 0:
        raise DomainError(f"The ticked lines do not agree with the statement: difference {diff:,.2f}. Tick the lines that match the bank statement.")
    rec = BankReconciliation.objects.create(organization=ba.organization, bank_account=ba, statement_date=upto, statement_balance=statement_balance,
                                            opening_balance=st["cleared_balance"], note=note or "", completed_by=user)
    for r in chosen:
        ClearedLine.objects.create(line_id=r["id"], reconciliation=rec)
    return rec


@transaction.atomic
def reconcile_undo(ba, user):
    """Undo the latest reconciliation of this bank account (its lines become open again)."""
    from .models import BankReconciliation
    rec = BankReconciliation.objects.filter(bank_account=ba).first()
    if rec is None:
        raise DomainError("There is no reconciliation to undo.")
    rec.delete()
    return rec
