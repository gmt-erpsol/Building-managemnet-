"""Meter readings in bulk: the monthly sheet (one screen, every meter) and Excel/CSV import.

Both go through services.record_reading, so every single row is checked exactly like a reading typed on its own
(later date, not lower than before, charge created for the tenant). Rows with a problem are reported with the reason;
the other rows are saved (each row is its own transaction)."""
import csv
import io
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.db import transaction

from apps.core.exceptions import DomainError

from . import services
from .models import Meter, MeterBill, UtilityCharge

MAX_ROWS = 2000
MAX_BYTES = 2 * 1024 * 1024
HEADERS = {"meter": {"meter", "meter number", "meter code", "code"},
           "date": {"date", "reading date", "new date"},
           "reading": {"reading", "new reading", "meter reading", "current reading"}}


def sheet(org):
    """Every active meter with its last reading: the rows of the monthly readings screen."""
    out = []
    for m in Meter.objects.filter(organization=org, is_active=True).select_related("unit", "property").order_by("property__name", "code"):
        last = m.readings.order_by("-date", "-id").first()
        out.append({"id": m.id, "code": m.code, "kind": m.kind, "uom": m.uom, "unit": m.unit.code if m.unit_id else "", "property": m.property.name,
                    "rate_per_unit": str(m.rate_per_unit), "billed": bool(m.unit_id and m.rate_per_unit > 0),
                    "last_date": last.date.isoformat() if last else None, "last_reading": str(last.reading) if last else None})
    return out


def _date(v, default=None):
    if v in (None, ""):
        if default:
            return default
        raise DomainError("The date is missing.")
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v).strip()[:10])
    except ValueError:
        raise DomainError(f"The date “{v}” is not valid. Write it as YYYY-MM-DD.")


def _num(v):
    if isinstance(v, str):
        v = v.replace(",", "").strip()
    try:
        return Decimal(str(v))
    except (InvalidOperation, ValueError):
        raise DomainError(f"“{v}” is not a number.")


def record_many(org, rows, default_date=None, user=None):
    """rows: [{"row": n, "meter_id": id or "meter": code, "reading": x, "date": optional}]. A row with an empty reading is skipped (not an error)."""
    if len(rows) > MAX_ROWS:
        raise DomainError(f"Too many rows (limit {MAX_ROWS}). Split the file.")
    by_id = {m.id: m for m in Meter.objects.filter(organization=org)}
    by_code = {m.code.strip().lower(): m for m in by_id.values()}
    saved, skipped, errors, charges = 0, 0, [], []
    for i, r in enumerate(rows, start=1):
        n = r.get("row", i)
        key = r.get("meter_id") if r.get("meter_id") not in (None, "") else r.get("meter")
        reading = r.get("reading")
        if reading in (None, "") or str(reading).strip() == "":
            skipped += 1
            continue
        label = str(key)
        try:
            if r.get("meter_id") not in (None, ""):
                m = by_id.get(int(r["meter_id"]))          # the screen sends ids: a meter whose code is "1" cannot be mixed up with id 1
            else:
                m = by_code.get(str(key).strip().lower())
            if not m:
                raise DomainError(f"There is no meter “{key}” in this company.")
            label = m.code
            when = _date(r.get("date"), default_date)
            with transaction.atomic():
                rec = services.record_reading(m, when, _num(reading), user)
            saved += 1
            c = UtilityCharge.objects.filter(reading=rec).first()
            if c:
                charges.append({"meter": m.code, "amount": str(c.amount)})
        except (DomainError, ValueError) as e:
            errors.append({"row": n, "meter": label, "message": str(e)})
    return {"saved": saved, "skipped": skipped, "errors": errors, "charges": len(charges), "charges_total": str(sum((Decimal(c["amount"]) for c in charges), Decimal("0")))}


def _norm(h):
    h = str(h or "").strip().lower()
    for k, names in HEADERS.items():
        if h in names:
            return k
    return None


def parse_upload(f):
    """Read a .csv or .xlsx upload into row dicts. Needs a Meter column and a Reading column; Date is optional."""
    if f.size > MAX_BYTES:
        raise DomainError("The file is too large (limit 2 MB).")
    name = (getattr(f, "name", "") or "").lower()
    raw = f.read()
    if name.endswith(".xlsx") or raw[:2] == b"PK":
        from openpyxl import load_workbook
        try:
            ws = load_workbook(io.BytesIO(raw), read_only=True, data_only=True).worksheets[0]
        except Exception:
            raise DomainError("The Excel file could not be read. Save it as .xlsx or .csv and try again.")
        table = [list(r) for r in ws.iter_rows(values_only=True)]
    else:
        text = raw.decode("utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(text[:2000], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        table = list(csv.reader(io.StringIO(text), dialect))
    table = [r for r in table if any(c not in (None, "") for c in r)]
    if not table:
        raise DomainError("The file is empty.")
    cols = {}
    for idx, h in enumerate(table[0]):
        k = _norm(h)
        if k and k not in cols:
            cols[k] = idx
    if "meter" not in cols or "reading" not in cols:
        raise DomainError("The first row must have the column names “Meter” and “Reading” (and optionally “Date”). Download the template to start.")
    rows = []
    for n, r in enumerate(table[1:], start=2):
        get = lambda k: (r[cols[k]] if k in cols and cols[k] < len(r) else None)
        if get("meter") in (None, ""):
            continue
        mv = get("meter")
        mv = int(mv) if isinstance(mv, float) and mv.is_integer() else mv      # Excel stores 1 as 1.0
        rows.append({"row": n, "meter": str(mv).strip(), "reading": get("reading"), "date": get("date")})
    return rows


def template(org, fmt="xlsx"):
    """Bytes + content type + file name of a ready-to-fill sheet: one line per active meter with its last reading."""
    head = ["Meter", "Unit", "Type", "Unit of measure", "Previous date", "Previous reading", "Date", "Reading"]
    lines = [[s["code"], s["unit"] or "common area", s["kind"], s["uom"], s["last_date"] or "", s["last_reading"] or "", "", ""] for s in sheet(org)]
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(head)
        w.writerows(lines)
        return buf.getvalue().encode("utf-8-sig"), "text/csv", "meter-readings-template.csv"
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Readings"
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True)
    for ln in lines:
        ws.append(ln)
    for col, wd in zip("ABCDEFGH", (16, 16, 14, 16, 16, 18, 14, 14)):
        ws.column_dimensions[col].width = wd
    ws2 = wb.create_sheet("How to fill")
    for t in ("Fill the Date (YYYY-MM-DD) and Reading columns, then upload the file. Leave Reading empty for a meter you did not read.",
              "Do not rename the columns Meter, Date and Reading. Other columns are only for your information.",
              "A reading must be later than the previous date and not lower than the previous reading."):
        ws2.append([t])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "meter-readings-template.xlsx"


# ---------------------------------------------------------------------------------------------------------
# Utility bills: the exact amount per meter and period (instead of readings), one by one, on one screen, or from a file.
BILL_HEADERS = {"meter": HEADERS["meter"], "amount": {"amount", "bill amount", "bill", "total", "amount to charge"},
                "start": {"period start", "from", "start", "start date"}, "end": {"period end", "to", "end", "end date"},
                "reference": {"reference", "bill no", "bill number", "bill no.", "invoice no"}}


def bill_sheet(org):
    """Every active meter that belongs to a unit (common-area meters have no tenant) with its last billed period."""
    out = []
    for m in Meter.objects.filter(organization=org, is_active=True, unit__isnull=False).select_related("unit", "property").order_by("property__name", "code"):
        last = m.bills.order_by("-period_end", "-id").first()
        out.append({"id": m.id, "code": m.code, "kind": m.kind, "unit": m.unit.code, "property": m.property.name,
                    "last_start": last.period_start.isoformat() if last else None, "last_end": last.period_end.isoformat() if last else None,
                    "last_amount": str(last.amount) if last else None})
    return out


def record_bills_many(org, rows, default_start=None, default_end=None, user=None):
    """rows: [{"row": n, "meter_id" or "meter": code, "amount": x, "start": optional, "end": optional, "reference": optional}].
    A row with an empty amount is skipped. Each row is its own transaction and goes through services.record_bill."""
    if len(rows) > MAX_ROWS:
        raise DomainError(f"Too many rows (limit {MAX_ROWS}). Split the file.")
    by_id = {m.id: m for m in Meter.objects.filter(organization=org)}
    by_code = {m.code.strip().lower(): m for m in by_id.values()}
    saved, skipped, errors, total = 0, 0, [], Decimal("0")
    for i, r in enumerate(rows, start=1):
        n = r.get("row", i)
        key = r.get("meter_id") if r.get("meter_id") not in (None, "") else r.get("meter")
        amt = r.get("amount")
        if amt in (None, "") or str(amt).strip() == "":
            skipped += 1
            continue
        label = str(key)
        try:
            if r.get("meter_id") not in (None, ""):
                m = by_id.get(int(r["meter_id"]))
            else:
                m = by_code.get(str(key).strip().lower())
            if not m:
                raise DomainError(f"There is no meter \u201c{key}\u201d in this company.")
            label = m.code
            start, end = _date(r.get("start"), default_start), _date(r.get("end"), default_end)
            with transaction.atomic():
                b = services.record_bill(m, start, end, _num(amt), user, str(r.get("reference") or ""))
            saved += 1
            total += b.amount
        except (DomainError, ValueError) as e:
            errors.append({"row": n, "meter": label, "message": str(e)})
    return {"saved": saved, "skipped": skipped, "errors": errors, "charges": saved, "charges_total": str(total)}


def parse_bill_upload(f):
    """Read a .csv or .xlsx upload: columns Meter and Amount (required); Period start, Period end, Bill no (optional)."""
    if f.size > MAX_BYTES:
        raise DomainError("The file is too large (limit 2 MB).")
    name = (getattr(f, "name", "") or "").lower()
    raw = f.read()
    if name.endswith(".xlsx") or raw[:2] == b"PK":
        from openpyxl import load_workbook
        try:
            ws = load_workbook(io.BytesIO(raw), read_only=True, data_only=True).worksheets[0]
        except Exception:
            raise DomainError("The Excel file could not be read. Save it as .xlsx or .csv and try again.")
        table = [list(r) for r in ws.iter_rows(values_only=True)]
    else:
        text = raw.decode("utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(text[:2000], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        table = list(csv.reader(io.StringIO(text), dialect))
    table = [r for r in table if any(c not in (None, "") for c in r)]
    if not table:
        raise DomainError("The file is empty.")
    cols = {}
    for idx, h in enumerate(table[0]):
        hh = str(h or "").strip().lower()
        for k, names in BILL_HEADERS.items():
            if hh in names and k not in cols:
                cols[k] = idx
    if "meter" not in cols or "amount" not in cols:
        raise DomainError("The first row must have the column names \u201cMeter\u201d and \u201cAmount\u201d (and optionally \u201cPeriod start\u201d, \u201cPeriod end\u201d, \u201cBill no\u201d). Download the template to start.")
    rows = []
    for n, r in enumerate(table[1:], start=2):
        get = lambda k: (r[cols[k]] if k in cols and cols[k] < len(r) else None)
        if get("meter") in (None, ""):
            continue
        mv = get("meter")
        mv = int(mv) if isinstance(mv, float) and mv.is_integer() else mv
        ref = get("reference")
        ref = int(ref) if isinstance(ref, float) and ref.is_integer() else ref
        rows.append({"row": n, "meter": str(mv).strip(), "amount": get("amount"), "start": get("start"), "end": get("end"), "reference": ref})
    return rows


def bill_template(org, fmt="xlsx"):
    head = ["Meter", "Unit", "Type", "Last billed to", "Period start", "Period end", "Amount", "Bill no"]
    lines = [[s["code"], s["unit"], s["kind"], s["last_end"] or "", "", "", "", ""] for s in bill_sheet(org)]
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(head)
        w.writerows(lines)
        return buf.getvalue().encode("utf-8-sig"), "text/csv", "utility-bills-template.csv"
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Bills"
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True)
    for ln in lines:
        ws.append(ln)
    for col, wd in zip("ABCDEFGH", (16, 14, 14, 16, 14, 14, 14, 16)):
        ws.column_dimensions[col].width = wd
    ws2 = wb.create_sheet("How to fill")
    for t in ("Fill Period start, Period end (YYYY-MM-DD) and Amount for each meter whose bill you want to charge. Leave Amount empty for the others.",
              "Amount is what the tenant is charged for the period, before the company's VAT. Bill no is the utility office bill number (optional).",
              "Do not rename the columns Meter, Amount, Period start, Period end and Bill no."):
        ws2.append([t])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "utility-bills-template.xlsx"
