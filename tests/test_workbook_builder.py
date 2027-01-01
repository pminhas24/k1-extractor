from excel.workbook_builder import build_workbook
from extractor.models import ExtractionResult, FieldValue, MultiCodeField
from tests.xl import table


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


def _values(ws):
    return [cell.value for row in ws.iter_rows() for cell in row if cell.value is not None]


def test_one_sheet_layout_has_the_k1s_and_the_warnings():
    assert build_workbook([_make_result()], "sheet").sheetnames == ["K-1s", "Warnings"]


def test_tabs_layout_has_overview_a_tab_per_k1_and_warnings():
    wb = build_workbook([_make_result("Alice"), _make_result("Bob")], "tabs")
    assert wb.sheetnames == ["Overview", "Alice", "Bob", "Totals", "Warnings"]


def test_one_sheet_has_one_column_per_k1():
    ws = build_workbook([_make_result("Alice"), _make_result("Bob")], "sheet")["K-1s"]
    header = next(r for r in ws.iter_rows(values_only=True) if r[0] == "On the form")
    assert header == ("On the form", "Field", "Alice", "Bob")


def test_overview_has_one_row_per_k1():
    ws = build_workbook([_make_result("Alice"), _make_result("Bob")], "tabs")["Overview"]
    assert [r[0] for r in table(ws, "Partner")] == ["Alice", "Bob"]


def test_partner_sheet_has_box_1_value():
    assert 45230 in _values(build_workbook([_make_result("John Smith")])["John Smith"])


def test_warnings_sheet_lists_warnings():
    ws = build_workbook([_make_result(warnings=["low_confidence: box_14"])])["Warnings"]
    assert table(ws) == [["test.pdf", "John Smith", "Box 14: Self-employment earnings (loss)",
                          "This was not in its usual place on the form. Check this value against the PDF."]]
