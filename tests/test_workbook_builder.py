import pytest
from excel.workbook_builder import build_workbook
from extractor.models import ExtractionResult, FieldValue, MultiCodeField


def _make_result(partner_name="John Smith", tax_year="2024", warnings=None, errors=None):
    return ExtractionResult(
        source_file="test.pdf",
        partner_name=partner_name,
        partner_ein="12-3456789",
        partnership_name="ABC Partners LLC",
        partnership_ein="98-7654321",
        tax_year=tax_year,
        vendor="drake",
        pages_used=[1],
        fields={
            "box_1": FieldValue("45,230", "high"),
            "box_2": FieldValue("", "not_found"),
            "box_20": [
                MultiCodeField("Z", "12,000", "high"),
                MultiCodeField("AH", "3,500", "high"),
            ],
        },
        warnings=warnings or [],
        errors=errors or [],
    )


def test_workbook_has_wide_sheet():
    wb = build_workbook([_make_result()])
    assert "Analysis" in wb.sheetnames


def test_workbook_has_summary_sheet():
    wb = build_workbook([_make_result()])
    assert "Summary" in wb.sheetnames


def test_workbook_has_partner_sheet():
    wb = build_workbook([_make_result(partner_name="John Smith")])
    assert any("John Smith" in name for name in wb.sheetnames)


def test_workbook_has_warnings_sheet():
    wb = build_workbook([_make_result(warnings=["low_confidence: box_1"])])
    assert "Warnings" in wb.sheetnames


def test_analysis_sheet_has_one_row_per_result():
    results = [_make_result("Alice"), _make_result("Bob")]
    wb = build_workbook(results)
    ws = wb["Analysis"]
    # Row 1 is header; rows 2+ are data.
    assert ws.max_row == 3


def test_summary_row_count():
    results = [_make_result("Alice"), _make_result("Bob")]
    wb = build_workbook(results)
    ws = wb["Summary"]
    assert ws.max_row == 3  # header + 2 data rows


def test_partner_sheet_has_box_1_value():
    result = _make_result("John Smith")
    wb = build_workbook([result])
    partner_sheet = next(wb[name] for name in wb.sheetnames if "John Smith" in name)
    values = [row[1].value for row in partner_sheet.iter_rows(min_row=2) if row[1].value]
    assert "45,230" in values


def test_warnings_sheet_lists_warnings():
    result = _make_result(warnings=["low_confidence: box_14"])
    wb = build_workbook([result])
    ws = wb["Warnings"]
    all_values = [cell.value for row in ws.iter_rows() for cell in row if cell.value]
    assert any("box_14" in str(v) for v in all_values)
