"""Part III amounts on the real 2025 IRS Schedule K-1 (Form 1065) layout.

On the 2025 form each amount is printed in a field box just BELOW its label,
and Part III has two columns side by side. Before this fix, find_value_right
had no column limit and only a 10pt window, so on a filled-in, flattened form:
  Box 5 = 8,000 was read as Box 6a, Box 15 = 9,900 as Box 4a,
  Box 20 code Z = 12,000 as Box 9c, and Box 2 = 2,500 was missed.
_AMOUNT_RE also rejected 250, 1,234.56 and 12000.

The PDFs here are built by tests/pdfs/generate_fixtures.py on top of the real
IRS form in tests/pdfs/test_k1_partner3.pdf (read only), with values printed
into the form's own field boxes and the fields removed, like a viewer's
"flatten". All identifiers are synthetic (GOAL.md constraint 3).
"""
import os
import sys

import pytest

from extractor.field_map import FIELD_MAP
from extractor.models import FieldValue
from extractor.orchestrator import extract_k1

PDF_DIR = os.path.join(os.path.dirname(__file__), "pdfs")
sys.path.insert(0, PDF_DIR)
import generate_fixtures as gen  # noqa: E402  (stdlib-only fixture generator)
sys.path.remove(PDF_DIR)

AMOUNT_KEYS = [k for k, d in FIELD_MAP.items()
               if k.startswith("box_") and not d.get("multi_code") and k != "box_16"]
MULTI_KEYS = [k for k, d in FIELD_MAP.items() if d.get("multi_code")]


def _form_pdf(tmp_path, values, name="form.pdf"):
    with open(os.path.join(PDF_DIR, gen.IRS_2025_FORM), "rb") as f:
        data = gen.build_flattened_2025_form(f.read(), values)
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


def _value(result, key):
    fv = result.fields[key]
    if isinstance(fv, list):
        return [(mc.code, mc.value) for mc in fv]
    return fv.value


def _warnings(result, key):
    return [w for w in result.warnings if w.startswith(f"{key}:")]


# ---------------------------------------------------------------- the reported bug

def test_reported_values_land_in_their_own_boxes(tmp_path):
    result = extract_k1(_form_pdf(tmp_path, {
        "box_2": "2,500",
        "box_5": "8,000",
        "box_15": [("A", "9,900")],
        "box_20": [("Z", "12,000")],
    }))
    assert result.errors == []
    assert _value(result, "box_2") == "2,500"
    assert _value(result, "box_5") == "8,000"
    assert _value(result, "box_6a") == ""
    assert _value(result, "box_15") == [("A", "9,900")]
    assert _value(result, "box_4a") == ""
    assert _value(result, "box_20") == [("Z", "12,000")]
    assert _value(result, "box_9c") == ""


def test_amount_with_no_code_in_a_multi_code_box_is_not_guessed(tmp_path):
    """Box 15 = 9,900 typed without a code letter: never moved into Box 4a,
    never invented a code; left out with a warning naming the box and amount."""
    result = extract_k1(_form_pdf(tmp_path, {"box_15": [("", "9,900")]}))
    assert _value(result, "box_15") == []
    assert _value(result, "box_4a") == ""
    warnings = _warnings(result, "box_15")
    assert len(warnings) == 1
    assert "9,900" in warnings[0] and "code" in warnings[0]


# ---------------------------------------------------------------- both columns, every box

def _distinct(i):
    return f"{(i + 1) * 1111:,}"


def test_every_left_column_amount_box_alone(tmp_path):
    for i, key in enumerate(AMOUNT_KEYS):
        value = _distinct(i)
        result = extract_k1(_form_pdf(tmp_path, {key: value}, name=f"{key}.pdf"))
        got = {k: _value(result, k) for k in AMOUNT_KEYS if _value(result, k)}
        assert got == {key: value}, key


def test_both_columns_filled_at_once(tmp_path):
    values = {key: _distinct(i) for i, key in enumerate(AMOUNT_KEYS)}
    codes = {}
    for j, key in enumerate(MULTI_KEYS):
        codes[key] = [("A", f"{(j + 1) * 101:,}"), ("B", f"{(j + 1) * 211:,}")]
    result = extract_k1(_form_pdf(tmp_path, {**values, **codes}))

    assert result.errors == []
    for key, value in values.items():
        assert _value(result, key) == value, key
    for key, pairs in codes.items():
        assert _value(result, key) == pairs, key
    assert not [w for w in result.warnings if w.split(":")[0] in values or w.split(":")[0] in codes]


@pytest.mark.parametrize("amount", ["250", "1,234.56", "12000", "(1,234)", "(1,234.56)", "0"])
def test_amount_formats_are_accepted(tmp_path, amount):
    result = extract_k1(_form_pdf(tmp_path, {"box_1": amount, "box_2": "2,500"}))
    assert _value(result, "box_1") == amount
    assert _value(result, "box_2") == "2,500"


# ---------------------------------------------------------------- never guess

def test_two_amounts_for_one_box_are_left_blank_with_a_warning():
    from extractor.orchestrator import _extract_fields
    from tests.conftest import make_word
    words = [
        make_word("Interest", 36, 300), make_word("income", 90, 300),
        make_word("1,000", 300, 300), make_word("2,000", 360, 300),
    ]
    fields, warnings = _extract_fields(words, None)
    assert fields["box_5"].value == ""
    assert fields["box_5"].confidence == "low"
    box5 = [w for w in warnings if w.startswith("box_5:")]
    assert len(box5) == 1 and "1,000" in box5[0] and "2,000" in box5[0]


# ---------------------------------------------------------------- the demo sample

DEMO = os.path.join(PDF_DIR, "k1_2025_demo.pdf")

DEMO_EXPECTED = {
    "box_1": "31,950",
    "box_2": "2,500",
    "box_5": "250",
    "box_14": [("A", "31,950")],
    "box_19": [("A", "7,500")],
    "box_20": [("Z", "12,000")],
    "capital_beginning": "20,000",
    "capital_contributions": "5,000",
    "capital_net_income": "31,950",
    "capital_other": "0",
    "capital_withdrawals": "7,500",
    "capital_ending": "49,450",
}


def test_demo_fixture_is_committed_and_reproducible(tmp_path):
    assert os.path.exists(DEMO), "run tests/pdfs/generate_fixtures.py"
    with open(DEMO, "rb") as f:
        assert f.read() == gen.build_k1_2025_demo()


def test_demo_every_value_lands_in_its_box():
    result = extract_k1(DEMO)
    assert result.errors == []
    assert result.warnings == []
    assert result.tax_year == "2025"
    assert result.partner_name == "Test Partner Demo"
    assert result.partner_ein == "000-55-2025"
    assert result.partnership_name == "Test Partnership Demo LLC"
    assert result.partnership_ein == "00-2025001"
    assert result.fields["partner_type"].value == "General partner or LLC member-manager"
    assert result.fields["entity_type"].value == "Individual"
    for key, expected in DEMO_EXPECTED.items():
        assert _value(result, key) == expected, key


def test_demo_box_1_and_box_14_keep_the_same_amount():
    result = extract_k1(DEMO)
    assert _value(result, "box_1") == "31,950"
    assert _value(result, "box_14") == [("A", "31,950")]


def test_demo_empty_boxes_stay_empty():
    result = extract_k1(DEMO)
    for key in AMOUNT_KEYS + MULTI_KEYS + [
        "liability_nonrecourse", "liability_qualified_nonrecourse", "liability_recourse",
    ]:
        if key in DEMO_EXPECTED:
            continue
        fv = result.fields[key]
        if isinstance(fv, list):
            assert fv == [], key
        else:
            assert isinstance(fv, FieldValue) and fv.value == "", key
            assert fv.confidence == "not_found", key


def test_demo_capital_account_adds_up():
    result = extract_k1(DEMO)

    def amount(key):
        text = result.fields[key].value.replace(",", "")
        return -float(text.strip("()")) if text.startswith("(") else float(text)

    total = (amount("capital_beginning") + amount("capital_contributions")
             + amount("capital_net_income") + amount("capital_other")
             - amount("capital_withdrawals"))
    assert total == amount("capital_ending") == 49450


@pytest.mark.parametrize("shift", [-3, 3])
def test_placement_tolerates_viewer_text_offsets(tmp_path, monkeypatch, shift):
    """Viewers place flattened text a point or two differently; still placed."""
    original = gen._baseline_for
    monkeypatch.setattr(gen, "_baseline_for",
                        lambda top, bottom, size: original(top, bottom, size) + shift)
    result = extract_k1(_form_pdf(tmp_path, {
        "box_1": "1,111", "box_2": "2,222", "box_5": "5,555",
        "box_14": [("A", "1,414")], "box_20": [("Z", "2,020")],
    }))
    assert _value(result, "box_1") == "1,111"
    assert _value(result, "box_2") == "2,222"
    assert _value(result, "box_5") == "5,555"
    assert _value(result, "box_14") == [("A", "1,414")]
    assert _value(result, "box_20") == [("Z", "2,020")]
    assert _value(result, "box_6a") == "" and _value(result, "box_9c") == ""


# ---------------------------------------------------------------- column limits
# Only Part III boxes start a column. Item J percentages ("20" before a "%") and
# the item A label "employer identification number" used to count as column
# starts, which blanked the capital account and the liabilities.

CAPITAL = {
    "capital_beginning": "20,000", "capital_contributions": "5,000",
    "capital_net_income": "31,950", "capital_other": "100",
    "capital_withdrawals": "7,500", "capital_ending": "49,550",
}
LIABILITY_ROWS = {   # (top, bottom) of each Item K1 row's field boxes
    "liability_nonrecourse": (528, 540),
    "liability_qualified_nonrecourse": (552, 564),
    "liability_recourse": (564, 576),
}


def _text_in_box(x_right, top, bottom, text, size=10):
    """A "text" entry for form_2025_ops: right-aligned at x_right in a field box."""
    x = round(x_right - 2 - gen._helv_width(text, size), 2)
    return (x, round(gen.FORM_H - gen._baseline_for(top, bottom, size), 2), size, text)


@pytest.mark.parametrize("percent", ["5", "20", "50"])
def test_item_j_percentages_do_not_blank_the_capital_account(tmp_path, percent):
    item_j = [_text_in_box(x_right, top, top + 12, percent, size=8)
              for top in (444, 456, 468) for x_right in (180, 288)]
    result = extract_k1(_form_pdf(tmp_path, {**CAPITAL, "text": item_j}))
    assert {k: _value(result, k) for k in CAPITAL} == CAPITAL


def test_liabilities_with_only_an_ending_amount_are_read(tmp_path):
    amounts = dict(zip(LIABILITY_ROWS, ["11,000", "22,000", "33,000"]))
    text = [_text_in_box(302.4, *LIABILITY_ROWS[k], v) for k, v in amounts.items()]
    result = extract_k1(_form_pdf(tmp_path, {"text": text}))
    assert {k: _value(result, k) for k in amounts} == amounts
    assert not [w for w in result.warnings if w.startswith("liability_")]


def test_liabilities_with_beginning_and_ending_amounts_are_both_read(tmp_path):
    text = []
    for i, row in enumerate(LIABILITY_ROWS.values()):
        text.append(_text_in_box(215.2, *row, f"{i + 1},100"))
        text.append(_text_in_box(302.4, *row, f"{i + 1},900"))
    result = extract_k1(_form_pdf(tmp_path, {"text": text}))
    for i, key in enumerate(LIABILITY_ROWS):
        assert _value(result, f"{key}_beginning") == f"{i + 1},100"
        assert _value(result, key) == f"{i + 1},900"
    assert not [w for w in result.warnings if w.startswith("liability_")]


def test_an_amount_between_the_liability_columns_is_read_as_neither(tmp_path):
    top, bottom = LIABILITY_ROWS["liability_recourse"]
    result = extract_k1(_form_pdf(tmp_path, {"text": [_text_in_box(240, top, bottom, "7,654")]}))
    for key in ("liability_recourse", "liability_recourse_beginning"):
        assert (_value(result, key), result.fields[key].confidence) == ("", "low")
        assert "7,654" in _warnings(result, key)[0]


@pytest.mark.parametrize("beginning,ending", [
    ("7,000", None),      # paid off during the year: not this year's liability
    ("7,000", "5"),       # a small ending amount looks like a box number
    ("7,000", "7,000"),
])
def test_a_beginning_liability_is_never_reported_as_the_ending_one(tmp_path, beginning, ending):
    row = LIABILITY_ROWS["liability_nonrecourse"]
    text = [_text_in_box(215.2, *row, beginning)]
    if ending:
        text.append(_text_in_box(302.4, *row, ending))
    result = extract_k1(_form_pdf(tmp_path, {"text": text}))
    assert _value(result, "liability_nonrecourse_beginning") == beginning
    assert _value(result, "liability_nonrecourse") == (ending or "")
    assert result.fields["liability_nonrecourse"].confidence == ("not_calibrated" if ending else "not_found")


def test_a_blank_partnership_ein_does_not_pick_up_box_4a(tmp_path):
    """Box 4a sits level with the item A label, one column over."""
    result = extract_k1(_form_pdf(tmp_path, {"box_4a": "4,444"}))
    assert result.partnership_ein == ""
    assert _value(result, "box_4a") == "4,444"
