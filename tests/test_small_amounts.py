"""Printed whole-dollar amounts from 1 to 23 look like box numbers. Inside a
box's amount area they are amounts; when that can't be told, the box is blank
with a warning."""
import pytest

from extractor.orchestrator import _extract_fields, extract_k1
from tests.conftest import make_word
from tests.test_part3_placement import (
    AMOUNT_KEYS, CAPITAL, LIABILITY_ROWS, MULTI_KEYS, _form_pdf, _text_in_box, _value, _warnings)


def _row(top, *cells):
    """Words of one printed row from (x, text) cells."""
    words = []
    for x, text in cells:
        for token in text.split():
            words.append(make_word(token, x, top))
            x = words[-1]["x1"] + 4
    return words


@pytest.mark.parametrize("first", [1, 8])
def test_every_part_iii_box_reads_small_amounts(tmp_path, first):
    values = {key: str(first + i % 16) for i, key in enumerate(AMOUNT_KEYS)}
    result = extract_k1(_form_pdf(tmp_path, values))
    assert {k: _value(result, k) for k in values} == values
    assert not [w for w in result.warnings if w.startswith("box_")]


@pytest.mark.parametrize("amount", ["1", "5", "23"])
def test_a_box_may_hold_its_own_number_as_an_amount(tmp_path, amount):
    """The form prints the box number left of the label, so a "5" in Box 5 is $5."""
    result = extract_k1(_form_pdf(tmp_path, {"box_1": amount, "box_5": amount}))
    assert (_value(result, "box_1"), _value(result, "box_5")) == (amount, amount)


def test_small_amounts_beside_right_column_codes(tmp_path):
    """Box 1 and Box 14 share a row: "12" is followed closely by Box 14's code."""
    values = {"box_1": "12", "box_11": [("A", "7"), ("B", "9")]}
    values.update({k: [("A", "3"), ("ZZ", "14")] for k in MULTI_KEYS if k not in ("box_11", "box_13")})
    result = extract_k1(_form_pdf(tmp_path, values))
    assert {k: _value(result, k) for k in values} == values


def test_small_code_amounts_level_with_a_code_in_the_next_column(tmp_path):
    values = {"box_11": [("A", "12"), ("B", "14")]}
    text = [_text_in_box(462, 466, 480, "Z"), _text_in_box(574, 466, 480, "8")]
    result = extract_k1(_form_pdf(tmp_path, {**values, "text": text}))
    assert _value(result, "box_11") == values["box_11"]
    assert _value(result, "box_20") == [("Z", "8")]


def test_a_small_amount_with_no_code_is_flagged(tmp_path):
    result = extract_k1(_form_pdf(tmp_path, {"box_15": [("", "9")]}))
    assert _value(result, "box_15") == []
    (warning,) = _warnings(result, "box_15")
    assert "9" in warning and "code" in warning


def test_small_capital_and_liability_amounts(tmp_path):
    capital = {k: str(i + 3) for i, k in enumerate(CAPITAL)}
    text = [_text_in_box(302.4, *row, str(i + 11)) for i, row in enumerate(LIABILITY_ROWS.values())]
    result = extract_k1(_form_pdf(tmp_path, {**capital, "text": text}))
    assert {k: _value(result, k) for k in capital} == capital
    assert [_value(result, k) for k in LIABILITY_ROWS] == ["11", "12", "13"]


@pytest.mark.parametrize("ending", [None, "7,000"])
def test_a_small_beginning_liability_stays_in_its_own_column(tmp_path, ending):
    row = LIABILITY_ROWS["liability_nonrecourse"]
    text = [_text_in_box(215.2, *row, "5")] + ([_text_in_box(302.4, *row, ending)] if ending else [])
    result = extract_k1(_form_pdf(tmp_path, {"text": text}))
    assert _value(result, "liability_nonrecourse_beginning") == "5"
    assert _value(result, "liability_nonrecourse") == (ending or "")


def test_an_empty_form_reads_no_box_number_as_an_amount(tmp_path):
    result = extract_k1(_form_pdf(tmp_path, {}))
    assert [k for k in AMOUNT_KEYS + MULTI_KEYS if _value(result, k)] == []
    assert not [w for w in result.warnings if w.startswith("box_")]


# ---------------------------------------------------------------- other layouts

def test_a_neighbours_box_number_is_not_an_amount():
    fields, warnings = _extract_fields(
        _row(300, (36, "Interest income"), (300, "21 Foreign taxes paid or accrued")), None)
    assert fields["box_5"].value == ""
    assert not [w for w in warnings if w.startswith("box_5:")]


def test_a_box_number_printed_before_the_amount_is_ignored():
    fields, _ = _extract_fields(_row(300, (36, "Interest income"), (300, "5"), (400, "1,234")), None)
    assert fields["box_5"].value == "1,234"


@pytest.mark.parametrize("cells", [
    [(300, "5")],                               # Box 5's own number, or $5?
    [(300, "12"), (340, "Foreign taxes")],      # a neighbour's number, or $12?
])
def test_a_number_that_could_be_either_is_blank_with_a_warning(cells):
    fields, warnings = _extract_fields(_row(300, (36, "Interest income"), *cells), None)
    assert (fields["box_5"].value, fields["box_5"].confidence) == ("", "low")
    (warning,) = [w for w in warnings if w.startswith("box_5:")]
    assert cells[0][1] in warning


def test_a_small_number_alone_beside_its_label_is_an_amount():
    fields, _ = _extract_fields(_row(300, (36, "Interest income"), (300, "12")), None)
    assert fields["box_5"].value == "12"


def test_a_percentage_is_not_an_amount():
    fields, _ = _extract_fields(_row(300, (36, "Interest income"), (300, "20 %")), None)
    assert fields["box_5"].value == ""


# ---------------------------------------------------------------- found in verification

@pytest.mark.parametrize("text", ["STMT", "USD", "see attached", "A"])
def test_a_small_number_followed_by_other_text_is_flagged(text):
    fields, warnings = _extract_fields(_row(300, (36, "Interest income"), (300, f"5 {text}")), None)
    assert (fields["box_5"].value, fields["box_5"].confidence) == ("", "low")
    assert len([w for w in warnings if w.startswith("box_5:")]) == 1


def test_a_small_number_followed_by_other_text_is_flagged_on_the_real_form(tmp_path):
    result = extract_k1(_form_pdf(tmp_path, {"box_5": "5 STMT", "box_15": [("", "7 STMT")]}))
    assert _value(result, "box_5") == "" and _value(result, "box_15") == []
    assert len(_warnings(result, "box_5")) == len(_warnings(result, "box_15")) == 1


@pytest.mark.parametrize("footer", [(), ((765, 36, "Test Tax Software"),)])
def test_a_page_number_is_not_a_box_20_amount(footer):
    words = (_row(300, (36, "Other information")) + _row(320, (46, "Z 12,000"))
             + _row(750, (300, "2")))
    for top, x, text in footer:
        words += _row(top, (x, text))
    fields, warnings = _extract_fields(words, None)
    assert [(c.code, c.value) for c in fields["box_20"]] == [("Z", "12,000")]
    assert not [w for w in warnings if w.startswith("box_20:")]


def test_a_page_number_right_under_the_last_label_is_not_read_as_its_amount():
    fields, warnings = _extract_fields(
        _row(740, (36, "Ending capital account")) + _row(752, (300, "2")), None)
    assert (fields["capital_ending"].value, fields["capital_ending"].confidence) == ("", "low")
    assert len([w for w in warnings if w.startswith("capital_ending:")]) == 1


REFERENCES = ["STMT 1", "See Statement 3", "SEE STMT 2", "See attached schedule 12", "Note 5", "Form 8"]


@pytest.mark.parametrize("text", REFERENCES)
def test_a_statement_reference_is_not_an_amount_on_the_real_form(tmp_path, text):
    result = extract_k1(_form_pdf(tmp_path, {"box_1": text, "box_9a": text}))
    for key in ("box_1", "box_9a"):
        assert _value(result, key) == ""
        assert len(_warnings(result, key)) == 1


@pytest.mark.parametrize("text", REFERENCES)
@pytest.mark.parametrize("top,x", [(300, 300), (312, 46)])
def test_a_statement_reference_is_not_an_amount_on_the_older_layout(text, top, x):
    words = _row(300, (36, "Interest income")) + _row(top, (x, text))
    fields, warnings = _extract_fields(words, None)
    assert (fields["box_5"].value, fields["box_5"].confidence) == ("", "low")
    assert len([w for w in warnings if w.startswith("box_5:")]) == 1


@pytest.mark.parametrize("footer", ["Page 1", "Page 1 of 2", "Statement 1", "See Statement 3"])
def test_a_footer_under_the_last_label_is_not_its_amount(footer):
    fields, _ = _extract_fields(
        _row(740, (36, "Ending capital account")) + _row(752, (300, footer)), None)
    assert fields["capital_ending"].value == ""


def test_a_clear_amount_beside_a_statement_reference_is_kept():
    fields, _ = _extract_fields(
        _row(300, (36, "Interest income"), (200, "STMT 1"), (400, "1,234")), None)
    assert fields["box_5"].value == "1,234"


def test_a_lone_small_number_far_below_the_last_code_is_flagged():
    """Not on the page's last row, so it isn't the page number."""
    words = (_row(300, (36, "Other information")) + _row(320, (46, "Z 12,000"))
             + _row(380, (300, "9")) + _row(750, (36, "Test Tax Software")))
    _, warnings = _extract_fields(words, None)
    assert [w for w in warnings if w.startswith("box_20:") and "9" in w]


@pytest.mark.parametrize("size", [8, 10])
@pytest.mark.parametrize("down", [-1, 0, 1, 2])
def test_small_capital_amounts_level_with_the_printed_form_text(tmp_path, size, down):
    """The form prints "(attach explanation)" on the Other increase row."""
    from tests.test_part3_placement import gen
    rows = dict(gen.FORM_2025_CAPITAL_ROWS)
    text = [_text_in_box(302.4, top + down, bottom + down, "5", size) for top, bottom in rows.values()]
    result = extract_k1(_form_pdf(tmp_path, {"text": text}))
    assert {k: _value(result, k) for k in rows} == {k: "5" for k in rows}


def _on_page_two(words):
    return [{**w, "doctop": w["doctop"] + 792} for w in words]


@pytest.mark.parametrize("x", [100, 200, 306, 325])
def test_text_on_the_next_page_does_not_affect_a_small_amount(x):
    words = (_row(300, (36, "Interest income"), (300, "12"))
             + _on_page_two(_row(300, (x, "Supplemental information"))))
    fields, warnings = _extract_fields(words, None)
    assert fields["box_5"].value == "12"
    assert not [w for w in warnings if w.startswith("box_5:")]


@pytest.mark.parametrize("gap", [3, 12, 25])
def test_a_statement_reference_with_wide_spaces_is_still_doubtful(gap):
    words = _row(300, (36, "Interest income"), (300, "STMT"), (324 + gap, "3"))
    fields, _ = _extract_fields(words, None)
    assert (fields["box_5"].value, fields["box_5"].confidence) == ("", "low")
