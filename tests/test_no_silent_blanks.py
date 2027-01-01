"""A number printed near the boxes is either read or named in a warning.
Boxes that really are empty stay quiet."""
import os
import re

import pytest

from extractor.orchestrator import extract_all_k1s
from form_labels import review_notes
from tests.pdfs.generate_fixtures import (
    IRS_2025_FORM, K1_2025_DEMO, MULTI_PARTNER, build_fillable_2025_form, build_flattened_2025_form, build_pdf, k1_page)

PDFS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pdfs")
IDENTITY = {"item_g": "general", "text": K1_2025_DEMO["text"][:7]}
H = 792


def read(tmp_path, data):
    path = tmp_path / "k1.pdf"
    path.write_bytes(data)
    [k1] = extract_all_k1s(str(path))
    assert k1.errors == []
    return k1


def form(tmp_path, *printed, **values):
    """The real 2025 form. printed: (x, middle of the text from the page top, text)."""
    text = IDENTITY["text"] + [(x, H - y - 2.9, 10, t) for x, y, t in printed]
    with open(os.path.join(PDFS, IRS_2025_FORM), "rb") as f:
        return read(tmp_path, build_flattened_2025_form(f.read(), {**IDENTITY, **values, "text": text}))


def notes(k1, field="any"):
    return [n["message"] for n in review_notes(k1.warnings, k1.fields) if field in ("any", n["field"])]


def assert_named(k1, number, *where):
    named = [m for m in notes(k1) if number in m]
    assert named, f"{number} is not in {notes(k1)}"
    for text in where:
        assert any(text in m for m in named), (text, named)


# ------------------------------------------------------------------------ quiet

def test_an_empty_form_has_no_amount_warnings(tmp_path):
    k1 = form(tmp_path)
    assert notes(k1) == []


def test_a_form_with_every_box_right_is_quiet(tmp_path):
    k1 = form(tmp_path, **{k: v for k, v in K1_2025_DEMO.items() if k != "text"})
    assert notes(k1) == []
    assert k1.fields["box_1"].value == "31,950"


@pytest.mark.parametrize("extra", [
    [(36, 750, "Drake Software 2024")], [(300, 770, "Page 1 of 2")], [(300, 770, "1")],
    [(36, 750, "UltraTax CS v2024.1")], [(420, 765, "Schedule K-1 (Form 1065) 2024")]])
def test_footers_are_not_amounts(tmp_path, extra):
    k1 = read(tmp_path, build_pdf([k1_page(MULTI_PARTNER[0]) + extra]))
    assert notes(k1) == []


# -------------------------------------------------- numbers that fit no box

def test_a_number_too_far_below_its_box_is_named(tmp_path):
    lines = k1_page(MULTI_PARTNER[0]) + [(36, 330, "Interest income"), (300, 356, "4,321")]
    k1 = read(tmp_path, build_pdf([lines]))
    assert k1.fields["box_5"].value == ""
    assert k1.fields["box_5"].confidence == "low"
    assert_named(k1, "4,321", "page 1", "Box 5")


def test_a_box_21_amount_is_read(tmp_path):
    k1 = form(tmp_path, (540, 521, "1,234"))
    assert k1.fields["box_21"].value == "1,234" and notes(k1) == []


def test_item_n_amounts_are_read_and_not_blamed_on_the_capital_account(tmp_path):
    k1 = form(tmp_path, (250, 739, "6,543"))
    assert k1.fields["item_n_beginning"].value == "6,543"
    assert notes(k1, "capital_ending") == []


def test_an_amount_on_the_left_of_item_k_or_l_is_named(tmp_path):
    k1 = form(tmp_path, (100, 698, "8,765"))
    assert_named(k1, "8,765")


def test_a_number_in_an_older_box_this_app_does_not_know_is_named(tmp_path):
    lines = k1_page({**MULTI_PARTNER[0], "box_15": [("A", "500")]})
    y = max(top for _, top, _ in lines if top < 700) + 24
    lines += [(36, y, "16 Foreign transactions"), (60, y + 24, "B"), (200, y + 24, "9,876")]
    assert_named(read(tmp_path, build_pdf([lines])), "9,876", "16 Foreign transactions")


# ------------------------------------------- numbers printed in unusual ways

@pytest.mark.parametrize("text", ["1,234-", "<1,234>", "1,234*", "(1,234", "1,234)", "1.234,00", "1,234CR",
                                  "1,2345", "12,34", "$1,234.567", "A1,234", "1,234/5,678", "- 1,234", "+1,234",
                                  "1 234", "\x961,234"])
def test_an_unusual_number_in_a_box_is_blank_with_a_warning(tmp_path, text):
    k1 = form(tmp_path, (400, 85, text))
    assert (k1.fields["box_1"].value, k1.fields["box_1"].confidence) == ("", "low")
    assert any("234" in m or "12,34" in m for m in notes(k1, "box_1"))


@pytest.mark.parametrize("key,y", [("capital_net_income", 654), ("liability_recourse", 569)])
def test_an_unusual_number_in_items_k_and_l_is_named_too(tmp_path, key, y):
    k1 = form(tmp_path, (262, y, "1,234-"))
    assert k1.fields[key].value == ""
    assert "1,234-" in " ".join(notes(k1, key))


def test_a_negative_amount_with_spaced_parentheses_keeps_its_sign(tmp_path):
    k1 = form(tmp_path, (390, 85, "( 1,234 )"))
    assert k1.fields["box_1"].value == "(1,234)"
    assert notes(k1) == []


def test_withdrawals_inside_the_forms_own_parentheses_are_read_as_before(tmp_path):
    k1 = form(tmp_path, capital_withdrawals="7,500")
    assert k1.fields["capital_withdrawals"].value == "7,500"


# ------------------------------------------------- statement references

@pytest.mark.parametrize("text", ["See Stmt 24", "SEE STATEMENT 24", "STMT 24", "Stmt. 3", "24 STMT", "Stmt #24",
                                  "See Statement        24", "Statement 124", "See attached", "STMT", "See Statement",
                                  "VARIOUS"])
def test_a_statement_reference_is_never_an_amount(tmp_path, text):
    k1 = form(tmp_path, (345, 85, text))
    assert (k1.fields["box_1"].value, k1.fields["box_1"].confidence) == ("", "low")
    assert text.split()[0].strip(".") in " ".join(notes(k1, "box_1"))


@pytest.mark.parametrize("gap", [35, 60])
def test_a_statement_number_far_from_its_word_is_not_an_amount(tmp_path, gap):
    k1 = form(tmp_path, (334, 85, "See Stmt"), (334 + 40 + gap, 85, "24"))
    assert k1.fields["box_1"].value == ""
    assert "24" in " ".join(notes(k1, "box_1"))


def test_a_statement_number_on_the_next_line_is_not_an_amount(tmp_path):
    lines = k1_page(MULTI_PARTNER[0]) + [
        (36, 330, "Interest income"), (300, 330, "See Statement"), (300, 342, "24")]
    k1 = read(tmp_path, build_pdf([lines]))
    assert k1.fields["box_5"].value == ""
    assert "24" in " ".join(notes(k1, "box_5"))


def test_an_amount_beside_a_statement_reference_is_still_read(tmp_path):
    k1 = form(tmp_path, (334, 85, "Stmt 24"), (415, 85, "1,234"))
    assert k1.fields["box_1"].value == "1,234"


# ----------------------------------------------------------- letter-code boxes

@pytest.mark.parametrize("amount", ["See Stmt 24", "STMT", "5 STMT", "24 STMT", "STMT 1", "1,234 5,678"])
def test_a_code_without_one_clear_amount_is_named(tmp_path, amount):
    k1 = form(tmp_path, (454, 416, "Z"), (490, 416, amount), (454, 436, "AH"), (540, 436, "3,500"))
    assert [(c.code, c.value) for c in k1.fields["box_20"]] == [("AH", "3,500")]
    assert any("Z" in m and amount.split()[-1] in m for m in notes(k1, "box_20"))


@pytest.mark.parametrize("amount", ["1,234*", "<1,234>", "12,34"])
def test_an_unusual_amount_beside_a_code_is_named(tmp_path, amount):
    k1 = form(tmp_path, (454, 416, "Z"), (530, 416, amount))
    assert k1.fields["box_20"] == []
    assert amount in " ".join(notes(k1, "box_20"))


# --------------------------------------------------------------- nothing is lost

@pytest.mark.parametrize("x", [320, 345, 400, 452, 480, 545])
@pytest.mark.parametrize("y", range(70, 700, 45))
def test_a_number_anywhere_in_part_iii_is_read_or_named(tmp_path, x, y):
    k1 = form(tmp_path, (x, y, "98,765"))
    values = [v.value for fv in k1.fields.values() for v in (fv if isinstance(fv, list) else [fv])]
    assert "98,765" in values or "98,765" in " ".join(notes(k1)), (x, y)


@pytest.mark.parametrize("x", [60, 150, 210, 270])
@pytest.mark.parametrize("y", range(522, 700, 13))
def test_a_number_anywhere_in_items_k_and_l_is_read_or_named(tmp_path, x, y):
    k1 = form(tmp_path, (x, y, "98,765"))
    values = [v.value for fv in k1.fields.values() for v in (fv if isinstance(fv, list) else [fv])]
    assert "98,765" in values or "98,765" in " ".join(notes(k1)), (x, y)


def test_typed_fields_behave_as_before(tmp_path):
    with open(os.path.join(PDFS, IRS_2025_FORM), "rb") as f:
        data = build_fillable_2025_form(f.read(), {"box_1": "1,234", "box_21": "99"})
    k1 = read(tmp_path, data)
    assert k1.fields["box_1"].value == "1,234"
    assert k1.fields["box_21"].value == "99"


# ------------------------------------------- found by trying to break the above

def codes(k1, key):
    value = k1.fields[key]
    return [(c.code, c.value) for c in value] if isinstance(value, list) else []


def small_form(tmp_path, *printed):
    text = IDENTITY["text"] + [(x, H - y - 2, 7, t) for x, y, t in printed]
    with open(os.path.join(PDFS, IRS_2025_FORM), "rb") as f:
        return read(tmp_path, build_flattened_2025_form(f.read(), {**IDENTITY, "text": text}))


@pytest.mark.parametrize("spacing", [6.5, 7, 7.5, 7.9, 8.4, 11])
def test_close_code_lines_are_all_read(tmp_path, spacing):
    wanted = [("A", "1,000"), ("N", "2,000"), ("V", "3,000"), ("Z", "4,000")]
    k1 = small_form(tmp_path, *[(x, 414 + spacing * i, t) for i, (c, a) in enumerate(wanted)
                                for x, t in ((456, c), (540, a))])
    assert codes(k1, "box_20") == wanted
    assert notes(k1) == []


@pytest.mark.parametrize("shift", range(-10, 11, 2))
def test_amounts_shifted_from_their_codes_never_change_code_or_vanish(tmp_path, shift):
    wanted = [("A", "1,000"), ("N", "2,000"), ("Z", "3,000")]
    k1 = form(tmp_path, *[(x, 414 + 12 * i + d, t) for i, (c, a) in enumerate(wanted)
                          for x, t, d in ((456, c, 0), (540, a, shift))])
    got = codes(k1, "box_20")
    assert set(got) <= set(wanted)
    for _, amount in wanted:
        if amount not in [v for _, v in got]:
            assert_named(k1, amount)


@pytest.mark.parametrize("key,code_x,amount_x,top", [("box_20", 456, 540, 414), ("box_13", 320, 420, 545)])
@pytest.mark.parametrize("spacing", [8, 9, 10, 11, 12, 14])
@pytest.mark.parametrize("count", [2, 3])
def test_an_amount_never_moves_to_the_next_code(tmp_path, key, code_x, amount_x, top, spacing, count):
    wanted = [("A", "1,000"), ("N", "2,000"), ("V", "3,000")][:count]
    for shift in range(-spacing, spacing + 1):
        k1 = small_form(tmp_path, *[p for i, (c, a) in enumerate(wanted) for p in (
            (code_x, top + spacing * i, c), (amount_x, top + spacing * i + shift, a))])
        got = codes(k1, key)
        assert set(got) <= set(wanted), (shift, got, notes(k1))
        for _, amount in wanted:
            assert amount in [v for _, v in got] or any(amount in m for m in notes(k1)), (shift, amount, notes(k1))


@pytest.mark.parametrize("x,y,text,number", [
    (330, 700, "Section 199A W-2 wages 125000", "125000"), (330, 720, "UBIA 250000", "250000"),
    (460, 740, "AJ 75000", "75000")])
def test_an_amount_behind_a_word_low_in_part_iii_is_named(tmp_path, x, y, text, number):
    assert_named(form(tmp_path, (x, y, text)), number)


@pytest.mark.parametrize("printed,numbers", [
    ([(320, 473, "A 1,234 B 5,678")], ["1,234", "5,678"]), ([(320, 473, "A 1,234 $5,000")], ["5,000"]),
    ([(320, 473, "A 1,234 <500>")], ["500"]), ([(320, 473, "A 1,234 STMT 5,000")], ["5,000"]),
    ([(320, 473, "A 1,234 STMT")], ["1,234"]), ([(320, 473, "A 1,234 B")], ["1,234"]),
    ([(455, 414, "Z 1,000 AH 2,000")], ["1,000", "2,000"]), ([(455, 414, "A5000")], ["5000"])])
def test_nothing_behind_the_first_amount_of_a_code_line_is_dropped(tmp_path, printed, numbers):
    k1 = form(tmp_path, *printed)
    read_values = [v for key in ("box_11", "box_12", "box_13", "box_20") for _, v in codes(k1, key)]
    for number in numbers:
        if number not in read_values:
            assert_named(k1, number)


@pytest.mark.parametrize("text", [
    "See Stmts 24, 25", "See Stmts 3, 24", "STMT 1, 30", "See Stmt 24 & 26", "See Stmt 24 and 26",
    "Stmts 24 - 26", "See Stmts 24, 25, 26", "See Stmt24", "See Ref 24"])
def test_a_list_of_statements_is_never_an_amount(tmp_path, text):
    k1 = form(tmp_path, (330, 88, text))
    assert k1.fields["box_1"].value == "" and k1.fields["box_1"].confidence == "low"
    assert_named(k1, "24" if "24" in text else "30")
    k1 = form(tmp_path, (200, 630, text))
    assert k1.fields["capital_beginning"].value == ""
    assert notes(k1)


@pytest.mark.parametrize("printed", [
    [(340, 86, "See Stmt"), (430, 98, "24")], [(320, 86, "See Statement"), (433, 98, "5")],
    [(330, 86, "STMT"), (432, 98, "24")], [(320, 86, "See Stmts"), (400, 98, "24, 25")]])
def test_a_statement_number_on_the_next_line_is_never_an_amount(tmp_path, printed):
    k1 = form(tmp_path, *printed)
    assert k1.fields["box_1"].value == "" and k1.fields["box_1"].confidence == "low"
    assert notes(k1)


@pytest.mark.parametrize("text", ["Client 10234", "Partner 3", "K-1 #12 of 45", "v2025.1 18.2"])
@pytest.mark.parametrize("x", [36, 330, 480])
@pytest.mark.parametrize("y", [770, 778, 786])
def test_an_ordinary_footer_is_quiet(tmp_path, x, y, text):
    k1 = form(tmp_path, (x, y, text), **{k: v for k, v in K1_2025_DEMO.items() if k != "text"})
    assert notes(k1) == []


@pytest.mark.parametrize("text", ["Client 10234", "Partner 3", "K-1 #12 of 45", "v2025.1 18.2"])
@pytest.mark.parametrize("y", [720, 745])
def test_a_label_in_the_irs_use_area_is_quiet_but_an_amount_is_not(tmp_path, y, text):
    assert notes(form(tmp_path, (330, y, text))) == []
    assert_named(form(tmp_path, (330, y, "Income 4,321")), "4,321")


@pytest.mark.parametrize("text", [".50", "(.50)", "-.75", "$.50", ".99-", "=1234", "- 500", "500 -", "( 500"])
def test_cents_without_a_zero_are_read_or_named(tmp_path, text):
    k1 = form(tmp_path, (400, 88, text))
    if k1.fields["box_1"].value != text:
        assert k1.fields["box_1"].value == ""
        assert_named(k1, re.search(r"[\d.]+", text).group())


@pytest.mark.parametrize("text,number", [(".50", 0.5), ("(.50)", -0.5), ("-.75", -0.75), ("$.50", 0.5), (".", None)])
def test_cents_without_a_zero_are_numbers_in_excel(text, number):
    from excel.workbook_builder import _amount
    assert _amount(text) == number


def test_a_footer_under_box_20_is_not_an_amount_without_a_code(tmp_path):
    lines = [l for l in k1_page(MULTI_PARTNER[0]) if "Box 20" not in l[2]] + [
        (300, 690, "20 Other information"), (300, 706, "Z 12,000"), (300, 752, "Drake Software 2024")]
    k1 = read(tmp_path, build_pdf([lines]))
    assert codes(k1, "box_20") == [("Z", "12,000")]
    assert notes(k1) == []


def test_a_year_like_amount_behind_a_code_is_kept(tmp_path):
    k1 = form(tmp_path, (456, 414, "Z"), (466, 414, "2024"))
    assert codes(k1, "box_20") == [("Z", "2024")] or notes(k1)


DESCRIBED = [("UBIA of 1,500,000", "1,500,000"), ("UBIA of 250000", "250000"), ("Excess of $5,000", "5,000"),
             ("Total of 5000", "5000"), ("Cost no 5000", "5000"), ("Qualified REIT dividends no 500", "500"),
             ("Code Z 2000", "2000"), ("Wages 2050", "2050"), ("Wages 2024", "2024"), ("Section 1,250", "1,250")]


@pytest.mark.parametrize("text,number", DESCRIBED)
@pytest.mark.parametrize("x,y,code_x", [(466, 426, 456), (330, 556, 320)], ids=["box 20", "box 13"])
def test_an_amount_in_a_description_line_is_named(tmp_path, x, y, code_x, text, number):
    assert_named(form(tmp_path, (code_x, y - 12, "V"), (x, y, text)), number)
    assert_named(form(tmp_path, (code_x, y - 12, "A"), (code_x + 80, y - 12, "250"), (x, y + 10, text)), number)


@pytest.mark.parametrize("text,number", [d for d in DESCRIBED if d[0] != "Wages 2024"])
def test_an_amount_in_a_description_low_in_part_iii_is_named(tmp_path, text, number):
    assert_named(form(tmp_path, (330, 700, text)), number)


@pytest.mark.parametrize("text", ["Section 1231 gain", "Section 1250 gain", "Section 179 deduction", "Sec. 751",
                                  "Form 4952", "See Form 8990", "Net section 1231 gain"])
def test_a_section_number_under_the_codes_is_not_an_amount(tmp_path, text):
    printed = [(456, 414, "A"), (540, 414, "250"), (456, 428, "N"), (540, 428, "1,000")]
    k1 = form(tmp_path, *printed, (466, 442, text))
    assert codes(k1, "box_20") == [("A", "250"), ("N", "1,000")]
    assert notes(k1) == []
    assert_named(form(tmp_path, *printed, (466, 442, text + " 5,000")), "5,000")
    assert_named(form(tmp_path, *printed, (466, 442, text + " total 5000")), "5000")


@pytest.mark.parametrize("text,number", [("Current year 5000", "5000"), ("UBIA of 500", "500"), ("Total of 500", "500")])
def test_a_plain_amount_behind_year_or_of_is_named(tmp_path, text, number):
    assert_named(form(tmp_path, (330, 700, text)), number)
