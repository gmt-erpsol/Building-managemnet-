"""Excel (.xlsx) and PDF exports of the main reports. GET /api/v1/export/<kind>/?fmt=xlsx|pdf&as_of=&start=&end=&tenant=

Every export is built from the same service functions as the on-screen reports, so the numbers cannot differ.
PDF uses the built-in Helvetica font, which has no Ethiopic (Ge'ez) letters: names written in Amharic/Tigrigna appear as blanks in PDF;
use Excel when names contain Ethiopic script."""
import io
from datetime import date
from decimal import Decimal

from django.http import HttpResponse
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from .exceptions import DomainError
from .permissions import FINANCE_READ, PAYABLES_READ, ModuleLicensed, OrgRolePermission


def _d(v, default=None):
    try:
        return date.fromisoformat(v) if v else default
    except ValueError:
        raise DomainError("Dates must be written YYYY-MM-DD.")


def _num(v):
    return float(v) if isinstance(v, Decimal) else v


# ---------------------------------------------------------------- report providers: (title, subtitle, head, rows, foot)
def trial_balance(org, q):
    from apps.accounting import services as acc
    as_of = _d(q.get("as_of"), date.today())
    d = acc.trial_balance(org, as_of)
    return ("Trial balance", f"As of {as_of}", ["Code", "Account", "Debit", "Credit"],
            [[r["code"], r["name"], r["debit"], r["credit"]] for r in d["rows"]], ["", "Total", d["total_debit"], d["total_credit"]])


def income_statement(org, q):
    from apps.accounting import services as acc
    end = _d(q.get("end"), date.today())
    start = _d(q.get("start"), date(end.year, 1, 1))
    d = acc.income_statement(org, start, end)
    rows = [["", "REVENUE", ""]] + [[r["code"], r["name"], r["amount"]] for r in d["revenue"]] + [["", "Total revenue", d["total_revenue"]]]
    rows += [["", "EXPENSES", ""]] + [[r["code"], r["name"], r["amount"]] for r in d["expenses"]] + [["", "Total expenses", d["total_expenses"]]]
    return ("Income statement", f"{start} to {end}", ["Code", "Account", "Amount"], rows, ["", "Net income", d["net_income"]])


def balance_sheet(org, q):
    from apps.accounting import services as acc
    as_of = _d(q.get("as_of"), date.today())
    d = acc.balance_sheet(org, as_of)
    rows = [["", "ASSETS", ""]] + [[r["code"], r["name"], r["amount"]] for r in d["assets"]] + [["", "Total assets", d["total_assets"]]]
    rows += [["", "LIABILITIES", ""]] + [[r["code"], r["name"], r["amount"]] for r in d["liabilities"]] + [["", "Total liabilities", d["total_liabilities"]]]
    rows += [["", "EQUITY", ""]] + [[r["code"], r["name"], r["amount"]] for r in d["equity"]] + [["", "Current earnings", d["current_earnings"]],
                                                                                               ["", "Total equity", d["total_equity"]]]
    return ("Balance sheet", f"As of {as_of}", ["Code", "Account", "Amount"], rows, ["", "Total liabilities + equity", d["total_liabilities"] + d["total_equity"]])


def receivable_aging(org, q):
    from apps.billing import services as bill
    as_of = _d(q.get("as_of"), date.today())
    d = bill.aging(org, as_of)
    keys = ["current", "1_30", "31_60", "61_90", "over_90", "total"]
    return ("Receivables aging", f"As of {as_of}", ["Tenant", "Current", "1-30", "31-60", "61-90", "Over 90", "Total"],
            [[r["tenant"]] + [r[k] for k in keys] for r in d["rows"]], ["Total"] + [d["totals"][k] for k in keys])


def tenant_statement(org, q):
    from apps.billing import services as bill
    from apps.leasing.models import Tenant
    t = Tenant.objects.filter(organization=org, pk=q.get("tenant") or 0).first()
    if t is None:
        raise DomainError("Choose a tenant.")
    start, end = _d(q.get("start")), _d(q.get("end"))
    d = bill.tenant_statement(org, t, start, end)
    rows = [["", "Opening balance", "", "", "", "", "", d["opening_balance"]]] + [[r["date"], r["type"], r["ref"], r["net"], r["tax"], r["debit"], r["credit"], r["balance"]] for r in d["rows"]]
    return (f"Tenant statement - {d['tenant']}", f"{start or 'start'} to {end or date.today()}", ["Date", "Type", "Reference", "Amount excl. VAT", "VAT", "Debit", "Credit", "Balance"],
            rows, ["", "Closing balance", "", "", "", "", "", d["closing_balance"]])


def payables_aging(org, q):
    from apps.procurement import services as ps
    as_of = _d(q.get("as_of"), date.today())
    d = ps.payables_aging(org, as_of)
    keys = ["current", "1_30", "31_60", "61_90", "over_90", "total"]
    return ("Payables aging", f"As of {as_of}", ["Supplier", "Current", "1-30", "31-60", "61-90", "Over 90", "Total"],
            [[r["supplier"]] + [r[k] for k in keys] for r in d["rows"]], ["Total"] + [d["totals"][k] for k in keys])


def stock(org, q):
    from apps.procurement import services as ps
    d = ps.stock_valuation(org)
    return ("Stock valuation (weighted average cost)", f"As of {date.today()}", ["Code", "Item", "Unit", "Quantity", "Average cost", "Value"],
            [[i["code"], i["name"], i["uom"], i["qty"], i["avg_cost"], i["value"]] for i in d["items"]], ["", "Total", "", "", "", d["total_value"]])


def asset_register(org, q):
    from apps.assets import services as asv
    d = asv.register(org)
    return ("Fixed asset register", f"As of {date.today()}", ["Code", "Asset", "Property", "In service", "Life (months)", "Cost", "Accumulated", "Net book value", "Status"],
            [[r["code"], r["name"], r["property"], r["in_service_date"], r["life_months"], r["cost"], r["accumulated"], r["net_book_value"],
              "Active" if r["active"] else "Disposed"] for r in d["rows"]], ["Total (active)", "", "", "", "", d["total_cost"], d["total_accumulated"], d["total_nbv"], ""])


def invoices(org, q):
    from apps.billing.models import Invoice
    start, end = _d(q.get("start")), _d(q.get("end"), date.today())
    qs = Invoice.objects.filter(organization=org).select_related("tenant").order_by("issue_date", "id")
    if start:
        qs = qs.filter(issue_date__gte=start)
    qs = qs.filter(issue_date__lte=end)
    rows = [[i.number, i.get_kind_display() if hasattr(i, "get_kind_display") else i.kind, str(i.tenant), i.issue_date, i.due_date, i.subtotal, i.tax_amount, i.total,
             i.amount_paid, i.status] for i in qs]
    return ("Invoices", f"{start or 'start'} to {end}", ["Number", "Type", "Tenant", "Issued", "Due", "Subtotal", "Tax", "Total", "Paid", "Status"], rows,
            ["Total", "", "", "", "", sum((r[5] for r in rows), Decimal("0")), sum((r[6] for r in rows), Decimal("0")), sum((r[7] for r in rows), Decimal("0")),
             sum((r[8] for r in rows), Decimal("0")), ""])


REPORTS = {
    "trial-balance": (trial_balance, "accounting"), "income-statement": (income_statement, "accounting"), "balance-sheet": (balance_sheet, "accounting"),
    "receivable-aging": (receivable_aging, "billing"), "tenant-statement": (tenant_statement, "billing"), "invoices": (invoices, "billing"),
    "payables-aging": (payables_aging, "procurement"), "stock": (stock, "procurement"), "asset-register": (asset_register, "accounting"),
}


# ---------------------------------------------------------------- writers
def to_xlsx(org_name, title, subtitle, head, rows, foot):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31].replace("/", "-")
    ws.append([org_name])
    ws.append([title])
    ws.append([subtitle])
    ws.append([])
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True, size=13)
    ws["A2"].font = Font(bold=True, size=12)
    for c in ws[5]:
        c.font = Font(bold=True)
    for r in rows + ([foot] if foot else []):
        ws.append([_num(v) if not isinstance(v, date) else v for v in r])
    for row in ws.iter_rows(min_row=6):
        for c in row:
            if isinstance(c.value, float):
                c.number_format = "#,##0.00"
                c.alignment = Alignment(horizontal="right")
    if foot:
        for c in ws[ws.max_row]:
            c.font = Font(bold=True)
    for i, col in enumerate(ws.columns, 1):
        width = max((len(str(c.value)) for c in col if c.value is not None and c.row >= 5), default=8)
        ws.column_dimensions[ws.cell(row=5, column=i).column_letter].width = min(max(width + 2, 10), 48)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"


def to_pdf(org_name, title, subtitle, head, rows, foot):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    buf = io.BytesIO()
    wide = len(head) > 5
    page = landscape(A4) if wide else A4
    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=12 * mm, title=title)
    st = getSampleStyleSheet()

    def fmt(v):
        return f"{v:,.2f}" if isinstance(v, Decimal) else ("" if v is None else str(v))
    data = [head] + [[fmt(v) for v in r] for r in rows] + ([[fmt(v) for v in foot]] if foot else [])
    numeric = {i for i in range(len(head)) if any(isinstance(r[i], Decimal) for r in rows[:50] if i < len(r))}
    t = Table(data, repeatRows=1)
    style = [("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef7")),
             ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c8cfda")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
    style += [("ALIGN", (i, 0), (i, -1), "RIGHT") for i in numeric]
    if foot:
        style += [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#f3f5f9"))]
    t.setStyle(TableStyle(style))
    doc.build([Paragraph(org_name, st["Title"]), Paragraph(f"<b>{title}</b>", st["Heading3"]), Paragraph(subtitle, st["Normal"]), Spacer(1, 6 * mm), t])
    return buf.getvalue(), "application/pdf", "pdf"


class ExportView(APIView):
    permission_classes = [IsAuthenticated, ModuleLicensed, OrgRolePermission]
    module_key = None

    def initial(self, request, *args, **kwargs):
        entry = REPORTS.get(kwargs.get("kind"))
        self.module_key = entry[1] if entry else "accounting"
        self.read_roles = FINANCE_READ if self.module_key == "accounting" else PAYABLES_READ if (self.module_key == "procurement" and kwargs.get("kind") == "payables-aging") else None
        super().initial(request, *args, **kwargs)

    def get(self, request, kind):
        entry = REPORTS.get(kind)
        if entry is None:
            raise DomainError("Unknown report. Available: " + ", ".join(REPORTS))
        fmt = (request.query_params.get("fmt") or "xlsx").lower()
        if fmt not in ("xlsx", "pdf"):
            raise DomainError("fmt must be xlsx or pdf.")
        org = request.user.organization
        title, subtitle, head, rows, foot = entry[0](org, request.query_params)
        try:
            body, ctype, ext = (to_xlsx if fmt == "xlsx" else to_pdf)(org.name, title, subtitle, head, rows, foot)
        except ImportError as e:
            raise DomainError(f"Export library missing ({e.name}). Run: pip install -r requirements.txt")
        resp = HttpResponse(body, content_type=ctype)
        resp["Content-Disposition"] = f'attachment; filename="{kind}-{date.today()}.{ext}"'
        return resp
