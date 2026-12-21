"""Amounts are written to Excel as numbers; identifiers and the tax year as text."""
import io

import pytest
from openpyxl import load_workbook

from excel.workbook_builder import build_workbook
from extractor.models import ExtractionResult, FieldValue, MultiCodeField


def _export(fields, **kw):
    """Build, save and reopen the workbook, as Excel would see it."""
    result = ExtractionResult(**{**dict(
        source_file="demo.pdf", partner_name="Test Partner Alpha", partner_ein="000-11-2345",
        partnership_name="Test Partnership Alpha LLC", partnership_ein="00-1111111",
        tax_year="2025", vendor="generic", pages_used=[0], warnings=[], errors=[],
        fields={
            "partner_ein": FieldValue("000-11-2345", "high"),
            "partnership_ein": FieldValue("00-1111111", "high"),
            **fields,
        }), **kw})
    buf = io.BytesIO()
    build_workbook([result]).save(buf)
    return load_workbook(io.BytesIO(buf.getvalue()))


def _analysis(wb, header):
    ws = wb["Analysis"]
    col = next(c.column for c in ws[1] if c.value.startswith(header))
    return ws.cell(row=2, column=col)


def _partner(wb, label):
    return next(row[1] for row in wb["Test Partner Alpha"].iter_rows(min_row=2)
                if str(row[0].value).strip().startswith(label))


@pytest.mark.parametrize("text,number", [
    ("45,230", 45230), ("12000", 12000), ("250", 250), ("0", 0),
    ("1,234.56", 1234.56), ("$1,234", 1234),
    ("(7,500)", -7500), ("(1,234.56)", -1234.56), ("$(7,500)", -7500), ("-250", -250),
])
def test_amounts_are_numeric_on_both_sheets(text, number):
    wb = _export({"box_1": FieldValue(text, "high")})
    for cell in (_analysis(wb, "Box 1:"), _partner(wb, "Box 1:")):
        assert cell.data_type == "n"
        assert cell.value == number


def test_number_format_has_separators_and_parentheses_and_keeps_cents():
    wb = _export({"box_1": FieldValue("(7,500)", "high"), "box_5": FieldValue("1,234.56", "high")})
    assert _analysis(wb, "Box 1:").number_format == "#,##0;(#,##0)"
    assert _analysis(wb, "Box 5:").number_format == "#,##0.00;(#,##0.00)"
    assert _partner(wb, "Box 1:").number_format == "#,##0;(#,##0)"


def test_multi_code_amounts_are_numeric_on_the_partner_sheet():
    wb = _export({"box_20": [MultiCodeField("Z", "12,000", "high"),
                             MultiCodeField("AH", "(3,500)", "high")]})
    assert _partner(wb, "Box 20: Other Information Code Z").value == 12000
    assert _partner(wb, "Box 20: Other Information Code AH").value == -3500
    # Analysis keeps all codes of a box in one cell, so that cell is text.
    assert _analysis(wb, "Box 20:").value == "Z=12,000; AH=(3,500)"


def test_identifiers_and_tax_year_stay_text():
    wb = _export({"partner_ein": FieldValue("000112345", "high")}, partner_ein="000112345")
    for cell in (_analysis(wb, "Partner EIN"), _analysis(wb, "Partnership EIN"),
                 _analysis(wb, "Tax Year"), _partner(wb, "Partner SSN/TIN"),
                 _partner(wb, "Partnership EIN"), wb["Summary"]["B2"], wb["Summary"]["D2"]):
        assert cell.data_type == "s", cell.coordinate
    assert _analysis(wb, "Partner EIN").value == "000112345"
    assert _analysis(wb, "Tax Year").value == "2025"


@pytest.mark.parametrize("text", ["see statement", "12,34", "(1,234", "1,000 2,000"])
def test_text_that_is_not_an_amount_is_kept_as_typed(text):
    cell = _analysis(_export({"box_1": FieldValue(text, "high")}), "Box 1:")
    assert (cell.data_type, cell.value) == ("s", text)


def test_blank_amounts_still_show_a_dash():
    assert _analysis(_export({"box_1": FieldValue("", "not_found")}), "Box 1:").value == "—"
