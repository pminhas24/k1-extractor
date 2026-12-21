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


# ---------------------------------------------------------------- blank items

BELOW_KEYS = ("partnership_name", "partner_ein", "partner_name")


def _assert_blank_with_a_warning(result, key):
    assert _value(result, key) == "", key
    assert getattr(result, key) == "", key
    warnings = [w for w in result.warnings if key in w.split("(")[0]]
    assert len(warnings) == 1, (key, result.warnings)
    return warnings[0]


def test_blank_items_never_return_another_label_printed(tmp_path):
    result = _printed(tmp_path, box_1="1,000", box_6b="2,000", box_7="3,000")
    for key in BELOW_KEYS:
        _assert_blank_with_a_warning(result, key)


def test_blank_items_never_return_another_label_fillable(tmp_path):
    result = extract_k1(_fillable(tmp_path, {"box_1": "1,000", "entity_type": "Individual"}))
    for key in BELOW_KEYS:
        _assert_blank_with_a_warning(result, key)


@pytest.mark.parametrize("missing", BELOW_KEYS)
def test_one_blank_item_leaves_the_others_alone(tmp_path, missing):
    values = {"partnership_name": "Test Partnership Alpha LLC", "partner_ein": "000-11-2345",
              "partner_name": "Test Partner Alpha"}
    tops = dict(zip(BELOW_KEYS, (B_LINES[0], E_LINE, F_LINES[0])))
    result = _printed(tmp_path, *[_line(tops[k], v) for k, v in values.items() if k != missing])
    for key, value in values.items():
        if key == missing:
            _assert_blank_with_a_warning(result, key)
        else:
            assert _value(result, key) == value


def test_blank_items_on_the_older_single_column_layout():
    from extractor.orchestrator import _extract_fields
    from tests.conftest import make_word
    words = []
    for top, text in [(60, "B Partnership's name, address, city, state, and ZIP code"),
                      (115, "A Partnership's employer identification number 00-1111111"),
                      (140, "E Partner's SSN or TIN"),
                      (180, "F Name, address, city, state, and ZIP code"),
                      (235, "H General partner or LLC General partner"),
                      (255, "I1 What type of entity is this partner Individual")]:
        x = 36
        for token in text.split():
            words.append(make_word(token, x, top))
            x = words[-1]["x1"] + 4
    fields, warnings = _extract_fields(words, None)
    for key in BELOW_KEYS:
        assert fields[key].value == "", key
        assert any(key in w for w in warnings), key


# ---------------------------------------------------------------- SSN / TIN

@pytest.mark.parametrize("tin", [
    "000-11-2345", "00-1111111", "000112345", "***-**-1234", "XXX-XX-1234", "xxx-xx-1234",
    "**-***1234", "XX-XXX1234", "XXXXX1234", "000 11 2345",
])
def test_ssn_and_ein_shapes_are_accepted(tmp_path, tin):
    result = _printed(tmp_path, _line(E_LINE, tin))
    assert result.partner_ein == tin
    assert _warnings(result, "partner_ein") == []


@pytest.mark.parametrize("text", ["Test Partner Alpha", "APPLIED FOR", "000-11-23", "12,345",
                                  "000-11-23456", "***-**-****"])
def test_anything_else_in_item_e_is_left_blank_with_a_warning(tmp_path, text):
    result = _printed(tmp_path, _line(E_LINE, text))
    warning = _assert_blank_with_a_warning(result, "partner_ein")
    assert text in warning
    assert result.fields["partner_ein"].confidence == "low"


# ---------------------------------------------------------------- address only

ADDRESSES = [
    ("00 Example St", "Faketown, ZZ 00000"),
    ("1200 Broadway", "Faketown, ZZ 00000"),
    ("P.O. Box 12", "Faketown, ZZ 00000"),
    ("PO Box 12", "Faketown ZZ 00000-0000"),
    ("c/o Test Agent", "00 Example St"),
    ("Suite 400", "Faketown, ZZ 00000"),
    ("Faketown, ZZ 00000",),
]


@pytest.mark.parametrize("address", ADDRESSES)
@pytest.mark.parametrize("first_line", [0, 1])
def test_an_address_is_never_used_as_a_name_printed(tmp_path, address, first_line):
    lines = [_line(tops[first_line + i], text)
             for tops in (B_LINES, F_LINES) for i, text in enumerate(address)]
    result = _printed(tmp_path, *lines)
    for key in ("partnership_name", "partner_name"):
        assert address[0] in _assert_blank_with_a_warning(result, key)
        assert result.fields[key].confidence == "low"


def test_an_address_is_never_used_as_a_name_fillable(tmp_path):
    result = extract_k1(_fillable(tmp_path, {
        "partnership_name": "00 Example St\rFaketown, ZZ 00000",
        "partner_name": "\r00 Sample Ave\rFaketown, ZZ 00000"}))
    for key in ("partnership_name", "partner_name"):
        _assert_blank_with_a_warning(result, key)


@pytest.mark.parametrize("name", [
    "00 Example Street Partners LLC", "3T Test Company", "1200 Test Holdings", "Test Lane",
    "42 Test Trust", "Test Avenue Fund II, L.P.",
])
def test_names_that_resemble_addresses_are_kept(tmp_path, name):
    lines = [_line(tops[i], text) for tops in (B_LINES, F_LINES)
             for i, text in enumerate((name, "00 Example St", "Faketown, ZZ 00000"))]
    result = _printed(tmp_path, *lines)
    assert (result.partnership_name, result.partner_name) == (name, name)
