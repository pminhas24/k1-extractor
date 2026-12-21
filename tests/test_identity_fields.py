"""Items B, E and F: names and the SSN/TIN come from the item's own area only."""
import pytest

from extractor.orchestrator import extract_k1
from tests.test_fillable_forms import _fillable
from tests.test_part3_placement import _form_pdf, _value, _warnings

# Tops of the printed lines in each item's box on the 2025 form.
B_LINES = (194.5, 206.0, 217.5)
E_LINE = 279.0
F_LINES = (303.0, 314.5, 326.0)

LONG_NAME = "Test Partnership With A Very Long Fictional Name Holdings LLC"


def _line(top, text, x=40, size=8):
    """A form_2025_ops "text" entry whose printed line starts at `top`."""
    return (x, round(792 - top - 0.79 * size, 2), size, text)


def _printed(tmp_path, *lines, **values):
    return extract_k1(_form_pdf(tmp_path, {**values, "text": list(lines)}))


# ---------------------------------------------------------------- long names

def test_long_printed_names_are_read_to_the_end_of_the_line(tmp_path):
    partner = "Test Partner With A Very Long Fictional Family Trust Name"
    result = _printed(
        tmp_path,
        _line(B_LINES[0], LONG_NAME), _line(B_LINES[1], "00 Example St"),
        _line(F_LINES[0], partner), _line(F_LINES[1], "00 Sample Ave"))
    assert result.partnership_name == LONG_NAME
    assert result.partner_name == partner


def test_names_never_run_into_part_iii(tmp_path):
    """Box 4c's number and label are level with the partnership name, and Box 7's
    with the partner's; their amounts are printed one row down."""
    result = _printed(
        tmp_path,
        _line(B_LINES[0], LONG_NAME), _line(314.5, "Test Partner Alpha"),
        box_4c="4,444", box_7="7,777")
    assert result.partnership_name == LONG_NAME
    assert result.partner_name == "Test Partner Alpha"
    assert _value(result, "box_4c") == "4,444" and _value(result, "box_7") == "7,777"


def test_a_name_too_long_for_its_column_is_cut_there_and_flagged(tmp_path):
    name = LONG_NAME + " And Many More Fictional Words"
    result = _printed(tmp_path, _line(B_LINES[0], name))
    assert result.partnership_name and name.startswith(result.partnership_name)
    assert result.fields["partnership_name"].confidence == "low"
    (warning,) = _warnings(result, "partnership_name")
    assert "Part III" in warning
