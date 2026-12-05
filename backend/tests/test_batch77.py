"""Batch 77: leave/attendance reports per HR unit, bank reconciliation per bank account, bank list on invoices."""
from datetime import date
from decimal import Decimal as D

from apps.accounting.models import Account, BankAccount, JournalEntry, JournalLine
from apps.core.models import Role
from conftest import client_for, make_user

from tests.test_batch74 import _emp, _rows


def _units(api):
    hot = api.post("/api/v1/hr/units/", {"name": "Hotel", "code": "HOT"}, format="json").data
    mall = api.post("/api/v1/hr/units/", {"name": "Mall A", "code": "MA"}, format="json").data
    return hot, mall


def test_attendance_and_leave_reports_follow_the_unit(org, api):
    hot, mall = _units(api)
    h = _emp(api, full_name="H1", unit=hot["id"])
    m = _emp(api, full_name="M1", unit=mall["id"])
    for e, st in ((h, "present"), (h, "absent"), (m, "present")):
        day = "2026-03-02" if (e is h and st == "present") else "2026-03-03" if e is h else "2026-03-02"
        assert api.post("/api/v1/hr/attendance/", {"employee": e["id"], "date": day, "status": st}, format="json").status_code == 201
    full = api.get("/api/v1/hr/attendance/report/?month=2026-03").data
    assert [r["name"] for r in full["rows"]] == ["H1", "M1"] and full["totals"]["present"] == 2 and full["totals"]["absent"] == 1
    one = api.get(f"/api/v1/hr/attendance/report/?month=2026-03&unit={hot['id']}").data
    assert [r["name"] for r in one["rows"]] == ["H1"] and one["totals"]["present"] == 1
    assert api.get("/api/v1/hr/attendance/report/?month=2026-13").status_code == 400
    # leave
    api.post("/api/v1/hr/leaves/", {"employee": h["id"], "kind": "annual", "start_date": "2026-03-09", "end_date": "2026-03-10", "days": "2"}, format="json")
    api.post("/api/v1/hr/leaves/", {"employee": m["id"], "kind": "annual", "start_date": "2026-03-09", "end_date": "2026-03-09", "days": "1"}, format="json")
    lv = api.get(f"/api/v1/hr/leaves/report/?year=2026&unit={mall['id']}").data
    assert [r["name"] for r in lv["rows"]] == ["M1"] and D(str(lv["pending_days"])) == 1
    assert len(_rows(api.get(f"/api/v1/hr/leaves/?employee__unit={hot['id']}"))) == 1


def test_a_unit_manager_sees_only_their_unit_in_reports_summary_and_bulk_marking(org, api):
    hot, mall = _units(api)
    _emp(api, full_name="H1", unit=hot["id"])
    _emp(api, full_name="M1", unit=mall["id"])
    boss = make_user(org, Role.HR_MANAGER, "hr_hot")
    api.patch(f"/api/v1/hr/units/{hot['id']}/", {"staff": [boss.id]}, format="json")
    mine = client_for(boss)
    assert mine.post("/api/v1/hr/attendance/bulk/", {"date": "2026-03-05", "status": "present"}, format="json").data["created"] == 1   # not the mall's staff
    assert api.get("/api/v1/hr/attendance/?date=2026-03-05").data and len(_rows(api.get("/api/v1/hr/attendance/?date=2026-03-05"))) == 1
    rep = mine.get("/api/v1/hr/attendance/report/?month=2026-03").data
    assert [r["name"] for r in rep["rows"]] == ["H1"]
    assert mine.get("/api/v1/hr/summary/").data["headcount"] == 1


def _post(org, day, bank_acct, other, amount, side):
    e = JournalEntry.objects.create(organization=org, date=day, memo="t", number=f"T{JournalEntry.objects.count() + 1}")
    dr, cr = (bank_acct, other) if side == "in" else (other, bank_acct)
    JournalLine.objects.create(entry=e, account=dr, debit=D(amount))
    JournalLine.objects.create(entry=e, account=cr, credit=D(amount))
    JournalEntry.objects.filter(pk=e.pk).update(status="posted")
    return e


def test_bank_reconciliation_is_per_account_and_must_balance(org, api):
    a1 = Account.objects.create(organization=org, code="9141", name="CBE", type="asset")
    a2 = Account.objects.create(organization=org, code="9142", name="Awash", type="asset")
    inc = Account.objects.create(organization=org, code="9143", name="Income", type="revenue")
    b1 = api.post("/api/v1/accounting/bank-accounts/", {"name": "CBE", "account": a1.id, "is_default": True}, format="json").data
    b2 = api.post("/api/v1/accounting/bank-accounts/", {"name": "Awash", "account": a2.id}, format="json").data
    _post(org, date(2026, 3, 1), a1, inc, "1000", "in")
    _post(org, date(2026, 3, 5), a1, inc, "250", "out")
    _post(org, date(2026, 3, 6), a2, inc, "700", "in")
    url = f"/api/v1/accounting/bank-accounts/{b1['id']}/reconcile/"
    st = api.get(url + "?date=2026-03-31").data
    assert D(str(st["book_balance"])) == 750 and len(st["uncleared"]) == 2                    # only this bank's ledger lines
    ids = [r["id"] for r in st["uncleared"]]
    bad = api.post(url, {"date": "2026-03-31", "statement_balance": "800", "lines": ids}, format="json")
    assert bad.status_code == 400 and "difference" in str(bad.data).lower()                   # does not agree with the statement
    assert api.post(url, {"date": "2026-03-31", "statement_balance": "0", "lines": []}, format="json").status_code == 400
    ok = api.post(url, {"date": "2026-03-31", "statement_balance": "1000", "lines": ids[:1]}, format="json")
    assert ok.status_code == 200 and D(str(ok.data["cleared_balance"])) == 1000 and len(ok.data["uncleared"]) == 1
    # a line cannot be cleared twice, and the other bank account is untouched
    assert api.post(url, {"date": "2026-03-31", "statement_balance": "1000", "lines": ids[:1]}, format="json").status_code == 400
    other = api.get(f"/api/v1/accounting/bank-accounts/{b2['id']}/reconcile/?date=2026-03-31").data
    assert D(str(other["book_balance"])) == 700 and len(other["uncleared"]) == 1
    # undo the latest one
    undone = api.delete(url + "?date=2026-03-31").data
    assert D(str(undone["cleared_balance"])) == 0 and len(undone["uncleared"]) == 2
    assert api.delete(url).status_code == 400
    desk = client_for(make_user(org, Role.RECEPTIONIST, "desk_rec"))
    assert desk.get(url).status_code == 400                                                   # not for the front desk


def test_bank_accounts_carry_a_print_on_invoices_flag(org, api):
    a = Account.objects.create(organization=org, code="9151", name="CBE", type="asset")
    r = api.post("/api/v1/accounting/bank-accounts/", {"name": "CBE", "account": a.id, "account_number": "1000123", "show_on_invoices": False}, format="json")
    assert r.status_code == 201 and r.data["show_on_invoices"] is False
    a2 = Account.objects.create(organization=org, code="9152", name="Awash", type="asset")
    assert api.post("/api/v1/accounting/bank-accounts/", {"name": "Awash", "account": a2.id}, format="json").data["show_on_invoices"] is True
