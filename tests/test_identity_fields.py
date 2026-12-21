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


# ---------------------------------------------------------------- found in verification

def _older_layout(partnership_name, footer=()):
    """Word dicts for the single-column layout, with the given partnership name."""
    from tests.conftest import make_word
    words = []
    rows = [(60, 36, "B Partnership's name, address, city, state, and ZIP code"),
            (80, 46, partnership_name), (95, 46, "00 Example St, Faketown, ZZ 00000"),
            (115, 36, "A Partnership's employer identification number 00-1111111"),
            (140, 36, "E Partner's SSN or TIN"), (160, 46, "000-11-2345"),
            (180, 36, "F Name, address, city, state, and ZIP code"), (200, 46, "Diane Lane"),
            (215, 46, "00 Sample Ave, Faketown, ZZ 00000"),
            (235, 36, "H General partner or LLC General partner"),
            (255, 36, "I1 What type of entity is this partner Individual"), *footer]
    for top, x, text in rows:
        for token in text.split():
            words.append(make_word(token, x, top))
            x = words[-1]["x1"] + 4
    return words


@pytest.mark.parametrize("extra", range(1, 10))
def test_every_cut_off_name_is_flagged(tmp_path, extra):
    """Wherever the words happen to break at the edge of Part III."""
    name = "Test Partnership Of Greater Faketown And Its Surrounding Fictional Counties " + "x" * extra
    result = _printed(tmp_path, _line(B_LINES[0], name + " Limited"))
    assert name.startswith(result.partnership_name) and result.partnership_name
    assert len(_warnings(result, "partnership_name")) == 1


def test_wide_spaces_in_a_typed_name_do_not_end_it(tmp_path):
    result = extract_k1(_fillable(tmp_path, {"partner_name": "Test Partner          One"}))
    assert result.partner_name == "Test Partner One"


@pytest.mark.parametrize("name", ["Diane Lane", "Test Court", "Test Person Way", "Test Person Dr"])
def test_surnames_that_are_street_words_are_kept(tmp_path, name):
    result = _printed(tmp_path, _line(F_LINES[0], name),
                      _line(F_LINES[1], "00 Sample Ave, Faketown, ZZ 00000"))
    assert result.partner_name == name


@pytest.mark.parametrize("name", [
    "Test Credits Fund LLC", "Credits Fund LLC", "Alpha Distributions LLC", "Test Royalties Partners",
    "Test Interest Income Fund", "Test Recourse Capital LLC", "Test Other Deductions Trust",
])
def test_names_containing_a_box_label_are_kept(name):
    from extractor.orchestrator import _extract_fields
    fields, _ = _extract_fields(_older_layout(name), None)
    assert (fields["partnership_name"].value, fields["partner_name"].value) == (name, "Diane Lane")


def test_a_blank_name_does_not_return_a_box_label():
    from extractor.orchestrator import _extract_fields
    from tests.test_small_amounts import _row
    fields, _ = _extract_fields(
        _row(180, (36, "F Name, address, city, state, and ZIP code"))
        + _row(200, (36, "Ordinary business income (loss) 45,230")), None)
    assert fields["partner_name"].value == ""


@pytest.mark.parametrize("name", ["PO Box Holdings LLC", "Suite 16 Records"])
def test_names_that_start_like_a_mailing_address_are_kept(tmp_path, name):
    result = _printed(tmp_path, _line(F_LINES[0], name), _line(F_LINES[1], "00 Example St"))
    assert result.partner_name == name


@pytest.mark.parametrize("address", [
    ("12 Estate Dr", "Faketown, ZZ 00000"), ("100 Trust Way", "Faketown, ZZ 00000"),
    ("100 Capital", "Faketown, ZZ 00000"), ("Faketown, Texas 00000",), ("Faketown, ZZ",),
    ("MC 1234", "Faketown, ZZ 00000"), ("RR 2 Box 15", "Faketown, ZZ 00000"),
    ("Test Tower, 5th Floor", "Faketown, ZZ 00000"),
])
def test_unusual_addresses_are_not_names(tmp_path, address):
    result = _printed(tmp_path, *[_line(F_LINES[i], t) for i, t in enumerate(address)])
    assert address[0] in _assert_blank_with_a_warning(result, "partner_name")


@pytest.mark.parametrize("name", ["Test Person, MD", "Test Group, LP"])
def test_a_name_alone_with_a_title_is_kept(tmp_path, name):
    assert _printed(tmp_path, _line(F_LINES[0], name)).partner_name == name


@pytest.mark.parametrize("label", [
    "Beginning capital account 10,000", "Ending capital account 10,000", "Nonrecourse 5,000",
    "Recourse 5,000", "Qualified nonrecourse financing 5,000", "Other deductions see statement",
    "Distributions (see attached)", "Royalties STMT 1",
])
def test_a_blank_name_never_returns_the_next_label(label):
    from extractor.orchestrator import _extract_fields
    from tests.test_small_amounts import _row
    fields, _ = _extract_fields(
        _row(180, (36, "F Name, address, city, state, and ZIP code")) + _row(205, (36, label)), None)
    assert fields["partner_name"].value == ""


@pytest.mark.parametrize("reference", ["(see attached)", "(see statement)", "(attached)"])
def test_a_label_with_a_reference_in_brackets_is_not_a_name(reference):
    """Spaced as in a real PDF, where both words sit within 30pt of the label."""
    from extractor.orchestrator import _extract_fields
    from tests.conftest import make_word
    from tests.test_small_amounts import _row
    words = _row(180, (36, "F Name, address, city, state, and ZIP code"))
    words.append(make_word("Distributions", 36, 205, x1=80))
    x = 82
    for token in reference.split():
        words.append(make_word(token, x, 205, x1=x + 14))
        x += 16
    fields, _ = _extract_fields(words, None)
    assert fields["partner_name"].value == ""
