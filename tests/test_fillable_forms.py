"""Fillable K-1s saved without flattening keep their values in the form fields,
not in the page text. They used to come back blank with no warning."""
import os

import pdfplumber
import pytest

from extractor.orchestrator import extract_k1
from tests.test_part3_placement import PDF_DIR, _value, _warnings, gen

IDENTITY = {
    "partnership_ein": "00-2025001",
    "partnership_name": "Test Partnership Demo LLC\r00 Example St\rFaketown, ZZ 00000",
    "partner_ein": "000-55-2025",
    "partner_name": "Test Partner Demo\n00 Sample Ave\nFaketown, ZZ 00000",
    "entity_type": "Individual",
}
AMOUNTS = {k: f"{i + 1},{i + 101}" for i, k in enumerate(
    [k for k, names in gen.FORM_2025_FIELDS.items() if isinstance(names, str)
     and k.startswith(("box_", "capital_", "liability_", "item_n_"))])}
# The capital account adds up (40,100 + 6,200 + 13,300 + 1,400 - 8,500 = 52,500),
# so its totals check has nothing to flag; every amount is still unique.
AMOUNTS.update({
    "capital_beginning": "40,100", "capital_contributions": "6,200",
    "capital_net_income": "13,300", "capital_other": "1,400",
    "capital_withdrawals": "8,500", "capital_ending": "52,500",
})
CODES = {k: [("A", f"{i + 1},301"), ("ZZ", f"({i + 1},402)")] for i, k in enumerate(
    [k for k, names in gen.FORM_2025_FIELDS.items() if isinstance(names, list)])}


def _fillable(tmp_path, values, **kw):
    with open(os.path.join(PDF_DIR, gen.IRS_2025_FORM), "rb") as f:
        data = gen.build_fillable_2025_form(f.read(), values, **kw)
    path = tmp_path / "fillable.pdf"
    path.write_bytes(data)
    return str(path)


def test_the_values_are_really_only_in_the_form_fields(tmp_path):
    with pdfplumber.open(_fillable(tmp_path, {**IDENTITY, "box_1": "31,950"})) as pdf:
        text = pdf.pages[0].extract_text()
    assert "31,950" not in text and "Test Partner Demo" not in text


def test_every_form_field_lands_in_its_own_box(tmp_path):
    result = extract_k1(_fillable(tmp_path, {**IDENTITY, **AMOUNTS, **CODES}))
    assert result.errors == []
    assert result.partnership_ein == "00-2025001"
    assert result.partnership_name == "Test Partnership Demo LLC"
    assert result.partner_ein == "000-55-2025"
    assert result.partner_name == "Test Partner Demo"
    assert _value(result, "entity_type") == "Individual"
    assert {k: _value(result, k) for k in AMOUNTS} == AMOUNTS
    assert {k: _value(result, k) for k in CODES} == CODES
    # Item G is not ticked in this file; nothing else needs a look.
    assert [w for w in result.warnings if not w.startswith("partner_type:")] == []


def test_a_long_name_is_not_cut_off(tmp_path):
    name = "Test Partnership With A Very Long Obviously Fictional Name Holdings LLC"
    result = extract_k1(_fillable(tmp_path, {**IDENTITY, "partnership_name": name}))
    assert result.partnership_name == name


@pytest.mark.parametrize("amount", ["5", "20"])
def test_a_small_amount_in_a_field_is_not_taken_for_a_box_number(tmp_path, amount):
    result = extract_k1(_fillable(tmp_path, {**IDENTITY, "box_5": amount}))
    assert _value(result, "box_5") == amount


def test_item_j_field_percentages_are_not_amounts(tmp_path):
    result = extract_k1(_fillable(tmp_path, {
        **IDENTITY, "item_j_beginning": "20", "item_j_ending": "20", "capital_ending": "49,450"}))
    assert _value(result, "capital_ending") == "49,450"
    assert _value(result, "liability_nonrecourse") == ""


def test_both_liability_fields_are_read(tmp_path):
    result = extract_k1(_fillable(tmp_path, {
        **IDENTITY, "liability_nonrecourse_beginning": "1,100", "liability_nonrecourse": "1,900"}))
    assert _value(result, "liability_nonrecourse_beginning") == "1,100"
    assert _value(result, "liability_nonrecourse") == "1,900"


def test_only_a_beginning_liability_field_leaves_the_ending_one_empty(tmp_path):
    result = extract_k1(_fillable(tmp_path, {
        **IDENTITY, "liability_nonrecourse_beginning": "50,000"}))
    assert _value(result, "liability_nonrecourse_beginning") == "50,000"
    assert _value(result, "liability_nonrecourse") == ""


def test_values_that_are_also_printed_are_not_read_twice(tmp_path):
    printed = {"box_1": "31,950", "box_20": [("Z", "12,000")]}
    result = extract_k1(_fillable(tmp_path, {**IDENTITY, **printed}, printed=printed))
    assert _value(result, "box_1") == "31,950"
    assert _value(result, "box_20") == [("Z", "12,000")]


def test_text_in_an_amount_field_is_flagged(tmp_path):
    result = extract_k1(_fillable(tmp_path, {**IDENTITY, "box_1": "SEE STMT"}))
    assert _value(result, "box_1") == ""
    assert result.fields["box_1"].confidence == "low"
    (warning,) = _warnings(result, "box_1")
    assert "SEE STMT" in warning


@pytest.mark.parametrize("pair,shown", [(("Z", "STMT"), "Z STMT"), (("Z", ""), "Z")])
def test_a_code_without_an_amount_is_flagged(tmp_path, pair, shown):
    result = extract_k1(_fillable(tmp_path, {**IDENTITY, "box_20": [pair]}))
    assert _value(result, "box_20") == []
    (warning,) = _warnings(result, "box_20")
    assert shown in warning


def test_codes_beside_box_11_stay_in_box_20(tmp_path):
    """Box 20's third and fourth lines sit level with Box 11, one column over."""
    values = {"box_11": [("A", "1,101"), ("B", "1,102")],
              "box_20": [("A", "2,001"), ("B", "2,002"), ("Z", "2,003"), ("AH", "2,004")]}
    result = extract_k1(_fillable(tmp_path, {**IDENTITY, **values}))
    assert {k: _value(result, k) for k in values} == values
    assert _warnings(result, "box_11") == _warnings(result, "box_20") == []


@pytest.mark.parametrize("amount", ["2,100", "12500", "-2500", "$12000", "1234.56", "(7)", "20"])
def test_a_typed_amount_no_box_claims_is_flagged(tmp_path, amount):
    """No box of this app is there: say so instead of dropping the amount. (Box 21 was
    the example until the app learned to read it; its field is moved to an empty spot.)"""
    path = _fillable(tmp_path, {**IDENTITY, "box_1": "1,000", "box_21": amount})
    with open(path, "rb") as f:
        data = f.read()
    at = data.index(b"/Rect[", data.rindex(b"/V" + gen._pdf_text(amount)) - 900)
    rect = data[at:data.index(b"]", at) + 1]
    assert data.count(rect) >= 1
    with open(path, "wb") as f:
        f.write(data[:at] + b"/Rect[468 150 574 164]".ljust(len(rect)) + data[at + len(rect):])
    result = extract_k1(path)
    warnings = [w for w in result.warnings if w.startswith("form_fields:")]
    assert len(warnings) == 1
    assert amount in warnings[0] and "1,000" not in warnings[0]


def test_typed_years_percentages_and_id_numbers_are_not_flagged_as_amounts(tmp_path):
    result = extract_k1(_fillable(tmp_path, {
        **IDENTITY, "partnership_ein": "002025001", "partner_ein": "000552025",
        "year_end": "2025", "item_j_beginning": "33.33", "item_j_ending": "100"}))
    assert [w for w in result.warnings if w.startswith("form_fields:")] == []


def test_hidden_fields_are_ignored(tmp_path):
    """A field flagged hidden is not visible to a person reading the form."""
    path = _fillable(tmp_path, {"box_1": "31,950"})
    with open(path, "rb") as f:
        data = f.read()
    i = data.rindex(b"/F 4/FT/Tx")
    with open(path, "wb") as f:
        f.write(data[:i] + b"/F 2" + data[i + 4:])
    assert _value(extract_k1(path), "box_1") == ""


def test_unreadable_form_fields_give_a_clear_warning(tmp_path):
    """A broken field must never look like an empty box."""
    path = _fillable(tmp_path, {**IDENTITY, "box_1": "31,950"})
    with open(path, "rb") as f:
        data = f.read()
    i = data.rindex(b"/Rect[")
    with open(path, "wb") as f:
        f.write(data[:i] + b"/Rxct[" + data[i + 6:])
    result = extract_k1(path)
    warnings = [w for w in result.warnings if w.startswith("form_fields:")]
    assert len(warnings) == 1
    assert "could not be read" in warnings[0] and "page 1" in warnings[0]


def test_a_field_value_of_an_unknown_kind_gives_a_clear_warning(tmp_path):
    path = _fillable(tmp_path, {"box_1": "31,950"})
    with open(path, "rb") as f:
        data = f.read()
    value = gen._pdf_text("31,950")
    with open(path, "wb") as f:
        f.write(data.replace(b"/V" + value, b"/V" + b"<</A 1>>".ljust(len(value))))
    result = extract_k1(path)
    assert [w for w in result.warnings if w.startswith("form_fields:")]


def test_a_form_with_no_values_typed_in_has_no_form_field_warning():
    result = extract_k1(os.path.join(PDF_DIR, gen.IRS_2025_FORM))
    assert not [w for w in result.warnings if w.startswith("form_fields:")]
