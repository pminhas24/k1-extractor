"""Amounts printed a few points higher or lower than the form's own field boxes.

PDF viewers place flattened text a little differently. On the 2025 form the
capital account and liability rows are only about 12pt apart, and their
values sit on the label's own line. Before this fix, a capital amount printed
2 to 4pt higher than in k1_2025_demo.pdf was read as the row above's amount
with no warning ("below" rule: more than 4pt above its own label counted as
below the previous label), and Nonrecourse was dropped.

Every amount must be right, or blank with a warning; never moved to another
box. All values are synthetic (GOAL.md constraint 3).
"""
import pytest

from extractor.field_map import FIELD_MAP
from extractor.models import FieldValue
from extractor.orchestrator import _extract_fields, extract_k1
from tests.conftest import make_word
from tests.test_part3_placement import (
    CAPITAL, LIABILITY_ROWS, _form_pdf, _text_in_box, _value, _warnings, gen)

SHIFTS = range(-4, 5)   # negative = printed higher on the page

PART_III = {
    "box_1": "1,101", "box_2": "1,202", "box_3": "1,303", "box_4a": "1,404",
    "box_4b": "1,505", "box_4c": "1,606", "box_5": "1,707", "box_6a": "1,808",
    "box_6b": "1,909", "box_6c": "2,010", "box_7": "2,111", "box_8": "2,212",
    "box_9a": "2,313", "box_9b": "2,414", "box_9c": "2,515", "box_10": "2,616",
    "box_12": "2,717",
    "box_11": [("A", "3,101"), ("B", "3,102")],
    "box_13": [("A", "3,201"), ("W", "3,202")],
    "box_14": [("A", "3,301"), ("C", "3,302")],
    "box_15": [("A", "3,401"), ("E", "3,402")],
    "box_17": [("A", "3,501"), ("B", "3,502"), ("C", "3,503")],
    "box_18": [("A", "3,601"), ("C", "3,602"), ("D", "3,603")],
    "box_19": [("A", "3,701"), ("C", "3,702")],
    "box_20": [("A", "3,801"), ("B", "3,802"), ("N", "3,803"), ("Z", "3,804")],
}
# Adds up: 40,100 + 6,200 + 13,300 + 1,400 - 8,500 = 52,500.
SHIFT_CAPITAL = {
    "capital_beginning": "40,100", "capital_contributions": "6,200",
    "capital_net_income": "13,300", "capital_other": "1,400",
    "capital_withdrawals": "8,500", "capital_ending": "52,500",
}
SHIFT_LIABILITIES = {
    "liability_nonrecourse": "11,700",
    "liability_qualified_nonrecourse": "22,800",
    "liability_recourse": "33,900",
}
ROWS = {**SHIFT_CAPITAL, **SHIFT_LIABILITIES}


def _shifted_pdf(tmp_path, monkeypatch, shift, values, liabilities):
    original = gen._baseline_for
    monkeypatch.setattr(gen, "_baseline_for",
                        lambda top, bottom, size: original(top, bottom, size) + shift)
    text = [_text_in_box(302.4, *LIABILITY_ROWS[k], v) for k, v in liabilities.items()]
    return extract_k1(_form_pdf(tmp_path, {**values, "text": text}))


@pytest.mark.parametrize("shift", SHIFTS)
def test_every_amount_is_right_or_blank_with_a_warning(tmp_path, monkeypatch, shift):
    result = _shifted_pdf(tmp_path, monkeypatch, shift,
                          {**PART_III, **SHIFT_CAPITAL}, SHIFT_LIABILITIES)
    assert result.errors == []
    expected = {**PART_III, **ROWS}
    for key, fv in result.fields.items():
        value = _value(result, key)
        if key in expected and value == expected[key]:
            continue
        if key in ("partner_type", "partner_name", "partner_ein",
                   "partnership_name", "partnership_ein", "entity_type",
                   "final_k1", "amended_k1", "tax_year"):      # not amounts; read since 1.1
            continue
        # Anything else is blank, and blank where a value was printed is flagged.
        assert value in ("", []), (shift, key, value)
        if key in expected:
            assert _warnings(result, key), (shift, key)


@pytest.mark.parametrize("shift", SHIFTS)
def test_capital_and_liability_rows_keep_their_own_amounts(tmp_path, monkeypatch, shift):
    result = _shifted_pdf(tmp_path, monkeypatch, shift, SHIFT_CAPITAL, SHIFT_LIABILITIES)
    assert {k: _value(result, k) for k in ROWS} == ROWS
    assert not [w for w in result.warnings if w.startswith(("capital_", "liability_"))]


@pytest.mark.parametrize("shift", SHIFTS)
@pytest.mark.parametrize("row", list(ROWS))
def test_one_shifted_row_keeps_its_amount(tmp_path, monkeypatch, shift, row):
    """Only one row printed off its line, the rows around it where they belong."""
    capital = {k: v for k, v in SHIFT_CAPITAL.items() if k != row}
    liabilities = {k: v for k, v in SHIFT_LIABILITIES.items() if k != row}
    text = [_text_in_box(302.4, *LIABILITY_ROWS[k], v) for k, v in liabilities.items()]
    original = gen._baseline_for
    if row in SHIFT_CAPITAL:
        top, bottom = gen.FORM_2025_CAPITAL_ROWS[row]
    else:
        top, bottom = LIABILITY_ROWS[row]
    monkeypatch.setattr(gen, "_baseline_for", lambda t, b, size: original(t, b, size) + shift)
    text.append(_text_in_box(gen._CAP[1], top, bottom, ROWS[row]))
    monkeypatch.setattr(gen, "_baseline_for", original)
    result = extract_k1(_form_pdf(tmp_path, {**capital, "text": text}))
    assert {k: _value(result, k) for k in ROWS} == ROWS


def test_shifted_demo_values_stay_in_their_rows(tmp_path, monkeypatch):
    """The reported case: the demo's values printed 2 to 4pt higher."""
    for shift in (-2, -3, -4):
        result = _shifted_pdf(tmp_path, monkeypatch, shift,
                              {k: v for k, v in gen.K1_2025_DEMO.items()
                               if k.startswith("capital_")}, {})
        assert {k: _value(result, k) for k in CAPITAL} == {
            k: gen.K1_2025_DEMO[k] for k in CAPITAL}, shift
        monkeypatch.undo()


# ---------------------------------------------------------------- unclear rows

def _row(top, *cells):
    words = []
    for x, text in cells:
        for token in text.split():
            words.append(make_word(token, x, top))
            x = words[-1]["x1"] + 4
    return words


def test_an_amount_halfway_between_two_rows_is_blank_with_a_warning():
    """Rows 20pt apart (older layouts): 10pt from either label is on neither line."""
    words = (_row(600, (36, "Beginning capital account"))
             + _row(620, (36, "Capital contributed during the year"))
             + _row(610, (300, "5,000"))
             + _row(640, (36, "Current year net income (loss)"), (300, "31,950")))
    fields, warnings = _extract_fields(words, None)
    assert fields["capital_net_income"].value == "31,950"
    for key in ("capital_beginning", "capital_contributions"):
        assert (fields[key].value, fields[key].confidence) == ("", "low"), key
        assert [w for w in warnings if w.startswith(f"{key}:") and "5,000" in w], key
    assert all(fields[k].value != "5,000" for k in FIELD_MAP if isinstance(fields[k], FieldValue))


def test_an_amount_just_under_its_own_row_line_stays_with_that_row():
    words = (_row(600, (36, "Beginning capital account"))
             + _row(603, (300, "5,000"))
             + _row(620, (36, "Capital contributed during the year")))
    fields, warnings = _extract_fields(words, None)
    assert fields["capital_beginning"].value == "5,000"
    assert fields["capital_contributions"].value == ""
    assert not [w for w in warnings if w.startswith("capital_")]


# ---------------------------------------------------------------- capital totals

def _capital_words(values, top=600):
    labels = [FIELD_MAP[k]["label"] for k in CAPITAL]
    words = []
    for i, (label, key) in enumerate(zip(labels, CAPITAL)):
        cells = [(36, label)]
        if values.get(key):
            cells.append((300, values[key]))
        words += _row(top + 20 * i, *cells)
    return words


def _capital_warnings(warnings):
    return [w for w in warnings if w.startswith("capital_account:")]


@pytest.mark.parametrize("withdrawals", ["7,500", "(7,500)"])
def test_a_capital_account_that_adds_up_has_no_warning(withdrawals):
    values = {**CAPITAL, "capital_other": "100", "capital_withdrawals": withdrawals}
    fields, warnings = _extract_fields(_capital_words(values), None)
    assert {k: fields[k].value for k in CAPITAL} == values
    assert _capital_warnings(warnings) == []


@pytest.mark.parametrize("withdrawals", ["7,500", "(7,500)"])
def test_a_capital_account_that_does_not_add_up_is_flagged(withdrawals):
    values = {**CAPITAL, "capital_withdrawals": withdrawals, "capital_ending": "49,450"}
    fields, warnings = _extract_fields(_capital_words(values), None)
    # The values are never changed.
    assert {k: fields[k].value for k in CAPITAL} == values
    assert all(fields[k].confidence == "high" for k in CAPITAL)
    (warning,) = _capital_warnings(warnings)
    assert "49,550" in warning and "49,450" in warning


def test_negative_amounts_count_as_negative():
    values = {"capital_beginning": "20,000", "capital_contributions": "0",
              "capital_net_income": "(3,000)", "capital_other": "-500",
              "capital_withdrawals": "(1,000)", "capital_ending": "15,500"}
    fields, warnings = _extract_fields(_capital_words(values), None)
    assert _capital_warnings(warnings) == []


def test_a_negative_capital_total_is_shown_with_a_minus_sign():
    values = {"capital_beginning": "1,000", "capital_contributions": "0",
              "capital_net_income": "(3,000)", "capital_other": "0",
              "capital_withdrawals": "500", "capital_ending": "0"}
    _, warnings = _extract_fields(_capital_words(values), None)
    (warning,) = _capital_warnings(warnings)
    assert "-2,500" in warning


@pytest.mark.parametrize("missing", list(CAPITAL))
def test_no_totals_warning_unless_all_six_amounts_are_present(missing):
    values = {**CAPITAL, "capital_ending": "1", missing: ""}
    _, warnings = _extract_fields(_capital_words(values), None)
    assert _capital_warnings(warnings) == []


def test_cents_are_added_exactly():
    values = {"capital_beginning": "0.10", "capital_contributions": "0.20",
              "capital_net_income": "0", "capital_other": "0",
              "capital_withdrawals": "0", "capital_ending": "0.30"}
    _, warnings = _extract_fields(_capital_words(values), None)
    assert _capital_warnings(warnings) == []


def test_the_demo_capital_account_has_no_totals_warning():
    from tests.test_part3_placement import DEMO
    result = extract_k1(DEMO)
    assert _capital_warnings(result.warnings) == []


def test_the_totals_warning_is_on_a_pdf(tmp_path):
    result = extract_k1(_form_pdf(tmp_path, {**CAPITAL, "capital_ending": "40,000"}))
    assert {k: _value(result, k) for k in CAPITAL} == {**CAPITAL, "capital_ending": "40,000"}
    (warning,) = _capital_warnings(result.warnings)
    assert "49,550" in warning and "40,000" in warning


def test_a_page_number_under_a_clear_ending_amount_is_ignored():
    """Beside the row's own clear amount, a lone page number below it is not an amount."""
    words = (_row(740, (36, "Ending capital account"), (300, "10,000"))
             + _row(752, (300, "2")))
    fields, warnings = _extract_fields(words, None)
    assert fields["capital_ending"].value == "10,000"
    assert not [w for w in warnings if w.startswith("capital_ending:")]


def test_a_clear_amount_under_a_row_with_its_own_amount_is_flagged():
    """A second real amount just under the last row could be that row's: not guessed."""
    words = (_row(740, (36, "Ending capital account"), (300, "10,000"))
             + _row(752, (300, "9,000")))
    fields, warnings = _extract_fields(words, None)
    assert (fields["capital_ending"].value, fields["capital_ending"].confidence) == ("", "low")
    (warning,) = [w for w in warnings if w.startswith("capital_ending:")]
    assert "10,000" in warning and "9,000" in warning
