"""Bug fix: a field whose real value is 0 must extract/export as "0", not be treated
as absent. Root cause: extractor/field_extractor.py's _BOX_NUM_RE (meant to filter out
box-number labels like "14", "9a" bleeding through as values) also matches "0" — but
IRS K-1 box numbers start at 1, "0" is never a box number, only ever a real value.
A second-order form of the same bug: orchestrator.py's dedup pass treats two adjacent
fields that are both legitimately "0" as a bleed-through duplicate and wrongly clears
the second one.
"""
from unittest.mock import patch, MagicMock

from extractor.field_extractor import find_label_position, find_value_right
from extractor.orchestrator import extract_k1
from extractor.models import FieldValue
from excel.workbook_builder import build_workbook
from tests.conftest import make_word


def test_find_value_right_returns_zero_not_empty():
    words = [
        make_word("Other", 36, 100),
        make_word("increase", 90, 100),
        make_word("(decrease)", 160, 100),
        make_word("0", 420, 100),
    ]
    label_bbox = find_label_position(words, "Other increase (decrease)")
    assert find_value_right(words, label_bbox) == "0"


def _make_mock_page(words):
    page = MagicMock()
    page.extract_words.return_value = words
    return page


def _extract(words):
    mock_pdf = MagicMock()
    mock_pdf.pages = [_make_mock_page(words)]
    with patch("extractor.orchestrator.pdfplumber") as mock_plumber:
        mock_plumber.open.return_value.__enter__.return_value = mock_pdf
        return extract_k1("fake.pdf")


def test_capital_other_zero_value_extracted_not_not_found():
    words = [
        make_word("Other", 36, 100),
        make_word("increase", 90, 100),
        make_word("(decrease)", 160, 100),
        make_word("0", 420, 100),
    ]
    result = _extract(words)
    fv = result.fields["capital_other"]
    assert isinstance(fv, FieldValue)
    assert fv.value == "0"
    assert fv.confidence != "not_found"


def test_adjacent_legitimate_zeros_are_not_deduped_away():
    """Two different boxes both legitimately 0 must NOT be treated as bleed-through
    duplicates — only genuinely repeated nonzero amounts should trigger dedup."""
    words = [
        make_word("Interest", 36, 100), make_word("income", 84, 100),
        make_word("0", 420, 100),
        make_word("Ordinary", 36, 130), make_word("dividends", 90, 130),
        make_word("0", 420, 130),
    ]
    result = _extract(words)
    box5 = result.fields["box_5"]
    box6a = result.fields["box_6a"]
    assert isinstance(box5, FieldValue) and box5.value == "0"
    assert isinstance(box6a, FieldValue) and box6a.value == "0"


def test_zero_value_field_exports_as_zero_in_excel_not_dash():
    from extractor.models import ExtractionResult

    result = ExtractionResult(
        source_file="test.pdf", partner_name="John Smith", partner_ein="12-3456789",
        partnership_name="ABC Partners LLC", partnership_ein="98-7654321",
        tax_year="2024", vendor="drake", pages_used=[1],
        fields={"capital_other": FieldValue("0", "high")},
        warnings=[], errors=[],
    )
    wb = build_workbook([result])
    partner_sheet = next(wb[name] for name in wb.sheetnames if "John Smith" in name)
    values = [row[1].value for row in partner_sheet.iter_rows(min_row=2)]
    assert 0 in values
    row = next(r for r in partner_sheet.iter_rows(min_row=2, values_only=True)
               if r[0] == "Capital: Other Increase (Decrease)")
    assert row[1] == 0
