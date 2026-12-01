from datetime import date
from decimal import Decimal

import pytest

from apps.accounting import services as svc
from apps.accounting.models import Account, AccountingError, AccountingPeriod, JournalEntry, JournalLine
from conftest import TODAY


def jl(account, debit=0, credit=0):
    return {"account": account, "debit": debit, "credit": credit}


def test_balanced_journal_posts_and_gets_number(org):
    e = svc.create_journal(organization=org, date=TODAY, memo="rent",
                           lines=[jl("1110", debit=1000), jl("4000", credit=1000)])
    assert e.status == "posted" and e.number == "JV-2026-000001"


def test_numbers_are_sequential(org):
    a = svc.create_journal(organization=org, date=TODAY, lines=[jl("1000", 5), jl("3000", 0, 5)])
    b = svc.create_journal(organization=org, date=TODAY, lines=[jl("1000", 7), jl("3000", 0, 7)])
    assert (a.number, b.number) == ("JV-2026-000001", "JV-2026-000002")


def test_unbalanced_journal_rejected(org):
    with pytest.raises(AccountingError, match="not balanced"):
        svc.create_journal(organization=org, date=TODAY, lines=[jl("1110", 1000), jl("4000", 0, 900)])


def test_single_line_rejected(org):
    with pytest.raises(AccountingError):
        svc.create_journal(organization=org, date=TODAY, lines=[jl("1110", 1000)])


def test_failed_post_leaves_no_partial_journal(org):
    with pytest.raises(AccountingError):
        svc.create_journal(organization=org, date=TODAY, lines=[jl("1110", 1000), jl("4000", 0, 1)])
    assert JournalEntry.objects.filter(organization=org).count() == 0


def test_posted_journal_is_immutable(org):
    e = svc.create_journal(organization=org, date=TODAY, lines=[jl("1110", 100), jl("4000", 0, 100)])
    e.memo = "tampered"
    with pytest.raises(AccountingError):
        e.save()
    with pytest.raises(AccountingError):
        e.delete()
    line = e.lines.first()
    line.debit = Decimal("1")
    with pytest.raises(AccountingError):
        line.save()
    with pytest.raises(AccountingError):
        line.delete()
    with pytest.raises(AccountingError):
        JournalLine.objects.create(entry=e, account=line.account, debit=5)


def test_reversal_offsets_and_blocks_second_reversal(org):
    e = svc.create_journal(organization=org, date=TODAY, lines=[jl("1110", 100), jl("4000", 0, 100)])
    rev = svc.reverse_entry(e, date=TODAY)
    e.refresh_from_db()
    assert e.status == "reversed" and rev.status == "posted" and rev.reversal_of_id == e.id
    tb = svc.trial_balance(org)
    assert tb["balanced"] and all(r["debit"] == r["credit"] for r in tb["rows"])
    with pytest.raises(AccountingError):
        svc.reverse_entry(e, date=TODAY)


def test_closed_period_blocks_posting(org):
    AccountingPeriod.objects.filter(organization=org, start_date__lte=TODAY, end_date__gte=TODAY).update(is_closed=True)
    with pytest.raises(AccountingError, match="closed"):
        svc.create_journal(organization=org, date=TODAY, lines=[jl("1000", 1), jl("3000", 0, 1)])


def test_date_outside_any_period_rejected(org):
    with pytest.raises(AccountingError, match="No accounting period"):
        svc.create_journal(organization=org, date=date(2030, 1, 1), lines=[jl("1000", 1), jl("3000", 0, 1)])


def test_idempotency_key_prevents_duplicates(org):
    kw = dict(organization=org, date=TODAY, lines=[jl("1000", 10), jl("3000", 0, 10)], idempotency_key="rent-2026-03-L1")
    a, b = svc.create_journal(**kw), svc.create_journal(**kw)
    assert a.pk == b.pk and JournalEntry.objects.filter(organization=org).count() == 1


def test_cannot_use_other_orgs_account(org, org2):
    foreign = Account.objects.get(organization=org2, code="1000")
    with pytest.raises(AccountingError):
        svc.create_journal(organization=org, date=TODAY, lines=[jl(foreign, 1), jl("3000", 0, 1)])


def test_non_postable_account_rejected(org):
    Account.objects.filter(organization=org, code="1000").update(is_postable=False)
    with pytest.raises(AccountingError):
        svc.create_journal(organization=org, date=TODAY, lines=[jl("1000", 1), jl("3000", 0, 1)])


def test_db_constraint_rejects_two_sided_line(org):
    e = JournalEntry.objects.create(organization=org, date=TODAY)
    from django.db import IntegrityError, transaction
    with pytest.raises(IntegrityError), transaction.atomic():
        JournalLine.objects.create(entry=e, account=Account.objects.get(organization=org, code="1000"),
                                   debit=5, credit=5)


def test_financial_statements_reconcile_with_ledger(org):
    svc.create_journal(organization=org, date=TODAY, lines=[jl("1010", 10000), jl("3000", 0, 10000)])  # capital
    svc.create_journal(organization=org, date=TODAY, lines=[jl("1110", 3000), jl("4000", 0, 3000)])    # rent billed
    svc.create_journal(organization=org, date=TODAY, lines=[jl("5300", 500), jl("1010", 0, 500)])      # expense paid
    pl = svc.income_statement(org, date(2026, 1, 1), date(2026, 12, 31))
    assert pl["total_revenue"] == Decimal("3000.00") and pl["total_expenses"] == Decimal("500.00")
    assert pl["net_income"] == Decimal("2500.00")
    bs = svc.balance_sheet(org, date(2026, 12, 31))
    assert bs["balanced"] and bs["total_assets"] == Decimal("12500.00")
    assert svc.trial_balance(org)["balanced"]


def test_security_deposit_is_a_liability_not_income(org):
    svc.create_journal(organization=org, date=TODAY, lines=[
        jl(svc.mapped_account(org, "bank"), 5000), jl(svc.mapped_account(org, "tenant_deposits"), 0, 5000)])
    pl = svc.income_statement(org, date(2026, 1, 1), date(2026, 12, 31))
    bs = svc.balance_sheet(org, date(2026, 12, 31))
    assert pl["total_revenue"] == 0
    assert bs["total_liabilities"] == Decimal("5000.00") and bs["balanced"]


def test_unmapped_account_key_raises(org):
    from apps.accounting.models import AccountMapping
    AccountMapping.objects.filter(organization=org, key="bank").delete()
    with pytest.raises(AccountingError):
        svc.mapped_account(org, "bank")
