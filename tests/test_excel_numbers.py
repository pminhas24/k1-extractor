"""Amounts are written to Excel as numbers; identifiers and the tax year as text."""
import pytest

from extractor.models import ExtractionResult, FieldValue, MultiCodeField
from tests.xl import find, reopen


def _export(fields, **kw):
    """The side-by-side sheet and the K-1's own tab, saved and reopened."""
    result = ExtractionResult(**{**dict(
        source_file="demo.pdf", partner_name="Test Partner Alpha", partner_ein="000-11-2345",
        partnership_name="Test Partnership Alpha LLC", partnership_ein="00-1111111",
        tax_year="2025", vendor="generic", pages_used=[0], warnings=[], errors=[], fields=fields), **kw})
    return reopen([result], "sheet")["K-1s"], reopen([result], "tabs")["Test Partner Alpha"]


@pytest.mark.parametrize("text,number", [
    ("45,230", 45230), ("12000", 12000), ("250", 250), ("0", 0),
    ("1,234.56", 1234.56), ("$1,234", 1234),
    ("(7,500)", -7500), ("(1,234.56)", -1234.56), ("$(7,500)", -7500), ("-250", -250),
])
def test_amounts_are_numeric_on_both_sheets(text, number):
    for ws in _export({"box_1": FieldValue(text, "high")}):
        cell = find(ws, "Box 1")
        assert (cell.data_type, cell.value) == ("n", number)
        assert cell.alignment.horizontal == "right"


def test_number_format_has_separators_and_parentheses_and_keeps_cents():
    for ws in _export({"box_1": FieldValue("(7,500)", "high"), "box_5": FieldValue("1,234.56", "high")}):
        assert find(ws, "Box 1").number_format == "#,##0;(#,##0)"
        assert find(ws, "Box 5").number_format == "#,##0.00;(#,##0.00)"


def test_letter_codes_have_their_own_row_with_a_number():
    codes = [MultiCodeField("Z", "12,000", "high"), MultiCodeField("AH", "(3,500)", "high"),
             MultiCodeField("Z", "40", "high")]
    for ws in _export({"box_20": codes}):
        assert [find(ws, "Box 20 Z", nth=n).value for n in (0, 1)] == [12000, 40]
        assert find(ws, "Box 20 AH").value == -3500


@pytest.mark.parametrize("text, number", [
    ("7,500", -7500), ("(7,500)", -7500), ("-7,500", -7500), ("$7,500.25", -7500.25), ("0", 0),
    ("- 7,500", -7500), ("( 7,500 )", -7500), ("7,500-", -7500)])
def test_withdrawals_are_always_negative(text, number):
    for ws in _export({"capital_withdrawals": FieldValue(text, "high"), "capital_ending": FieldValue(text, "high")}):
        cell = find(ws, "Item L", nth=4)
        assert (cell.value, cell.data_type) == (number, "n")
        assert cell.number_format.endswith(")")
        assert find(ws, "Item L", nth=5).value == (-number if text[0] not in "(-" and text[-1] != "-" else number)   # only withdrawals


def test_identifiers_and_tax_year_stay_text():
    for ws in _export({"partner_ein": FieldValue("000112345", "high")}, partner_ein="000112345"):
        for label, text in (("Item E", "000112345"), ("Item A", "00-1111111"), ("Tax year", "2025")):
            assert (find(ws, label).data_type, find(ws, label).value) == ("s", text)


@pytest.mark.parametrize("text", ["see statement", "12,34", "(1,234", "1,000 2,000"])
def test_text_that_is_not_an_amount_is_kept_as_typed(text):
    for ws in _export({"box_1": FieldValue(text, "high")}):
        assert (find(ws, "Box 1").data_type, find(ws, "Box 1").value) == ("s", text)


def test_blank_amounts_still_show_a_dash():
    for ws in _export({"box_1": FieldValue("", "not_found")}):
        assert find(ws, "Box 1").value == "—"
