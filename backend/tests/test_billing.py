from datetime import date
from decimal import Decimal

import pytest

from apps.accounting import services as acc
from apps.billing import services as bill
from apps.billing.models import Invoice, Payment
from apps.core.exceptions import DomainError
from conftest import mk_lease

D = Decimal


def tb_amount(org, code, side):
    row = next((r for r in acc.trial_balance(org)["rows"] if r["code"] == code), None)
    return row[side] if row else D("0")


def test_invoice_has_configured_vat_and_balanced_journal(org, vat, active_lease):
    inv = bill.generate_invoices(org, date(2026, 1, 5))[0]
    assert (inv.subtotal, inv.tax_amount, inv.total) == (D("10500.00"), D("1575.00"), D("12075.00"))
    assert tb_amount(org, "1110", "debit") == D("12075.00")
    assert tb_amount(org, "4000", "credit") == D("10000.00") and tb_amount(org, "4300", "credit") == D("500.00")
    assert tb_amount(org, "2200", "credit") == D("1575.00")
    assert acc.trial_balance(org)["balanced"]


def test_without_configured_tax_rate_no_tax_is_charged(org, active_lease):
    inv = bill.generate_invoices(org, date(2026, 1, 5))[0]
    assert inv.tax_amount == 0 and inv.total == D("10500.00")


def test_tax_rate_respects_effective_dates(org, vat, active_lease):
    from apps.accounting.models import TaxRate
    TaxRate.objects.filter(pk=vat.pk).update(effective_to=date(2026, 1, 31))
    jan = bill.generate_invoices(org, date(2026, 1, 5))[0]
    feb = bill.generate_invoices(org, date(2026, 2, 5))[0]
    assert jan.tax_amount == D("1575.00") and feb.tax_amount == 0  # Feb is after the rate's effective_to


def test_billing_run_is_idempotent(org, vat, active_lease):
    assert len(bill.generate_invoices(org, date(2026, 3, 5))) == 3
    assert bill.generate_invoices(org, date(2026, 3, 5)) == []
    assert Invoice.objects.filter(organization=org).count() == 3


def test_payment_allocates_oldest_first_and_handles_partials(org, vat, tenant, active_lease):
    bill.generate_invoices(org, date(2026, 2, 5))
    p1 = bill.record_payment(org=org, tenant=tenant, amount=15000, method="cash", date=date(2026, 2, 6))
    jan, feb = Invoice.objects.order_by("issue_date", "id")
    assert jan.status == "paid" and feb.amount_paid == D("2925.00") and p1.allocated == D("15000.00")
    bill.record_payment(org=org, tenant=tenant, amount=9150, method="bank_transfer", date=date(2026, 2, 7))
    feb.refresh_from_db()
    assert feb.status == "paid"
    assert tb_amount(org, "1000", "debit") == D("15000.00") and tb_amount(org, "1010", "debit") == D("9150.00")


def test_overpayment_becomes_credit_applied_to_next_invoice(org, vat, tenant, active_lease):
    bill.generate_invoices(org, date(2026, 1, 5))
    p = bill.record_payment(org=org, tenant=tenant, amount=20000, method="cash", date=date(2026, 1, 6))
    assert p.unallocated == D("7925.00")
    mar = bill.generate_invoices(org, date(2026, 2, 5))[0]
    mar.refresh_from_db()
    assert mar.amount_paid == D("7925.00")


def test_duplicate_payment_reference_rejected(org, tenant, active_lease):
    bill.generate_invoices(org, date(2026, 1, 5))
    bill.record_payment(org=org, tenant=tenant, amount=100, method="telebirr", date=date(2026, 1, 6), reference="TB123")
    with pytest.raises(DomainError, match="duplicate"):
        bill.record_payment(org=org, tenant=tenant, amount=100, method="telebirr", date=date(2026, 1, 6), reference="TB123")
    # same reference under a different method is a different transaction
    bill.record_payment(org=org, tenant=tenant, amount=100, method="bank_transfer", date=date(2026, 1, 6), reference="TB123")


def test_every_receipt_gets_unique_number(org, tenant, active_lease):
    a = bill.record_payment(org=org, tenant=tenant, amount=10, method="cash", date=date(2026, 1, 6))
    b = bill.record_payment(org=org, tenant=tenant, amount=10, method="cash", date=date(2026, 1, 6))
    assert a.number != b.number and a.number.startswith("RCP-2026-")


def test_security_deposit_is_liability_not_income(org, tenant, active_lease):
    bill.record_payment(org=org, tenant=tenant, lease=active_lease, purpose="deposit", amount=30000, method="bank_transfer",
                        date=date(2026, 1, 2))
    assert tb_amount(org, "2100", "credit") == D("30000.00")
    assert acc.income_statement(org, date(2026, 1, 1), date(2026, 12, 31))["total_revenue"] == 0
    assert acc.balance_sheet(org, date(2026, 12, 31))["total_liabilities"] == D("30000.00")


def test_deposit_settlement_splits_refund_arrears_and_deduction(org, vat, tenant, active_lease):
    bill.generate_invoices(org, date(2026, 1, 5))
    bill.record_payment(org=org, tenant=tenant, lease=active_lease, purpose="deposit", amount=30000, method="bank_transfer",
                        date=date(2026, 1, 2))
    with pytest.raises(DomainError):
        bill.settle_deposit(active_lease, 1, 1, 1, date(2026, 6, 1))
    bill.settle_deposit(active_lease, 25000, 3000, 2000, date(2026, 6, 1))
    assert tb_amount(org, "2100", "credit") == tb_amount(org, "2100", "debit")  # liability cleared
    assert Invoice.objects.get(organization=org).amount_paid == D("3000.00")
    assert acc.income_statement(org, date(2026, 1, 1), date(2026, 12, 31))["total_revenue"] == D("12500.00")  # 10500 + 2000
    with pytest.raises(DomainError):
        bill.settle_deposit(active_lease, 0, 0, 0, date(2026, 6, 2))  # nothing left to settle


def test_credit_note_reverses_revenue_and_tax_and_reduces_balance(org, vat, tenant, active_lease):
    inv = bill.generate_invoices(org, date(2026, 1, 5))[0]
    cn = bill.create_credit_note(inv, D("1207.50"), "Rent concession", date(2026, 1, 20))
    inv.refresh_from_db()
    assert cn.total == D("1207.50") and inv.amount_paid == D("1207.50")
    assert tb_amount(org, "4000", "debit") == D("1000.00") and tb_amount(org, "2200", "debit") == D("157.50")
    assert acc.trial_balance(org)["balanced"]
    with pytest.raises(DomainError):
        bill.create_credit_note(inv, D("999999"), "too much", date(2026, 1, 21))


def test_statement_and_aging(org, vat, tenant, active_lease):
    bill.generate_invoices(org, date(2026, 1, 5))
    bill.record_payment(org=org, tenant=tenant, amount=5000, method="cash", date=date(2026, 1, 10))
    st = bill.tenant_statement(org, tenant)
    assert [r["type"] for r in st["rows"]] == ["Invoice", "Payment"] and st["closing_balance"] == D("7075.00")
    ag = bill.aging(org, date(2026, 2, 20))  # due 6 Jan -> 45 days past due
    assert ag["rows"][0]["31_60"] == D("7075.00") and ag["totals"]["total"] == D("7075.00")
    assert bill.aging(org, date(2026, 1, 3))["rows"][0]["current"] == D("12075.00")  # as of 3 Jan the 10 Jan payment has not happened yet


def test_billing_invoice_blocked_in_closed_period(org, vat, active_lease):
    from apps.accounting.models import AccountingPeriod
    from apps.accounting.models import AccountingError
    AccountingPeriod.objects.filter(organization=org, start_date=date(2026, 1, 1)).update(is_closed=True)
    with pytest.raises(AccountingError):
        bill.generate_invoices(org, date(2026, 1, 5))
    assert Invoice.objects.filter(organization=org).count() == 0  # nothing half-created
