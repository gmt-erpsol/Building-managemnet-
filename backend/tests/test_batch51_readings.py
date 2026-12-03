"""Batch 51: monthly readings sheet and Excel/CSV import. Every row goes through the same checks as a single reading."""
import io
from datetime import date
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.utilities import bulk, services as us
from apps.utilities.models import Meter, MeterReading, UtilityCharge

D = Decimal


@pytest.fixture
def meters(org, mall):
    a = Meter.objects.create(organization=org, property=mall.property, unit=mall.unit, code="EM-1", rate_per_unit=D("2.5"))
    b = Meter.objects.create(organization=org, property=mall.property, unit=mall.unit2, code="EM-2", rate_per_unit=D("2"))
    return a, b


def test_sheet_lists_every_meter_with_its_last_reading(org, meters):
    us.record_reading(meters[0], date(2026, 1, 31), 100)
    s = {r["code"]: r for r in bulk.sheet(org)}
    assert s["EM-1"]["last_reading"] == "100.000" or D(s["EM-1"]["last_reading"]) == D("100")
    assert s["EM-2"]["last_reading"] is None


def test_good_rows_are_saved_and_bad_rows_reported_with_reason(org, meters):
    a, b = meters
    us.record_reading(a, date(2026, 1, 31), 500)
    rows = [{"row": 1, "meter_id": a.id, "reading": "400"},                     # lower than before -> refused
            {"row": 2, "meter_id": b.id, "reading": "70"},                      # first reading -> saved as the starting point
            {"row": 3, "meter": "NOPE", "reading": "5"},                        # unknown meter
            {"row": 4, "meter_id": a.id, "reading": ""}]                        # empty -> skipped, not an error
    r = bulk.record_many(org, rows, date(2026, 2, 28))
    assert r["saved"] == 1 and r["skipped"] == 1 and len(r["errors"]) == 2
    assert "lower" in r["errors"][0]["message"] and r["errors"][0]["row"] == 1 and "no meter" in r["errors"][1]["message"].lower()
    assert MeterReading.objects.filter(meter=b).count() == 1 and MeterReading.objects.filter(meter=a).count() == 1


def test_a_later_reading_creates_the_tenant_charge(org, active_lease, meters):
    a = meters[0]
    us.record_reading(a, date(2026, 1, 31), 100)
    r = bulk.record_many(org, [{"row": 1, "meter_id": a.id, "reading": "300"}], date(2026, 2, 28))
    assert r["saved"] == 1 and r["charges"] == 1 and D(r["charges_total"]) == D("500.00")
    assert UtilityCharge.objects.count() == 1


def test_csv_upload_is_parsed_and_saved(org, meters):
    csv_text = "Meter,Date,Reading\nEM-1,2026-01-31,100\nem-2,2026-01-31,\nEM-1,2026-02-28,250\n"
    rows = bulk.parse_upload(SimpleUploadedFile("r.csv", csv_text.encode()))
    assert [x["meter"] for x in rows] == ["EM-1", "em-2", "EM-1"]
    r = bulk.record_many(org, rows)
    assert r["saved"] == 2 and r["skipped"] == 1 and not r["errors"]


def test_xlsx_template_round_trip(org, meters):
    from openpyxl import load_workbook
    data, ctype, name = bulk.template(org, "xlsx")
    wb = load_workbook(io.BytesIO(data))
    ws = wb["Readings"]
    assert [c.value for c in ws[1]][:1] == ["Meter"] and ws.max_row == 3
    ws["G2"], ws["H2"] = "2026-01-31", 120                      # fill the first meter
    out = io.BytesIO(); wb.save(out)
    rows = bulk.parse_upload(SimpleUploadedFile("t.xlsx", out.getvalue()))
    assert len(rows) == 2 and rows[0]["reading"] == 120
    assert bulk.record_many(org, rows)["saved"] == 1             # the second meter has no reading -> skipped


def test_file_without_the_right_columns_is_refused(org):
    from apps.core.exceptions import DomainError
    with pytest.raises(DomainError, match="Meter"):
        bulk.parse_upload(SimpleUploadedFile("x.csv", b"a,b\n1,2\n"))


def test_endpoints_work_over_http(org, api, meters):
    a = meters[0]
    r = api.get("/api/v1/utilities/readings/sheet/")
    assert r.status_code == 200 and len(r.data) == 2
    r = api.post("/api/v1/utilities/readings/bulk/", {"date": "2026-01-31", "rows": [{"row": 1, "meter_id": a.id, "reading": "10"}]}, format="json")
    assert r.status_code == 200 and r.data["saved"] == 1
    up = SimpleUploadedFile("r.csv", b"Meter,Date,Reading\nEM-1,2026-02-28,40\n")
    r = api.post("/api/v1/utilities/readings/import/", {"file": up}, format="multipart")
    assert r.status_code == 200 and r.data["saved"] == 1
    assert api.get("/api/v1/utilities/readings/template/?fmt=csv")["Content-Type"].startswith("text/csv")
