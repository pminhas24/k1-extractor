"""Items J, M and N, Box 21, the Final and Amended checkboxes, liability columns and the tax year."""
import os
import re

import pytest

from excel.workbook_builder import Choice
from extractor.orchestrator import extract_all_k1s, extract_k1
from extractor.other_items import find_tax_year
from tests.conftest import make_line
from tests.fake_scans import SCAN, pdf
from tests.test_page_view import client, fixture, read  # noqa: F401  (client is a fixture)
from tests.test_part3_placement import PDF_DIR, _form_pdf, _value, _warnings, gen
from tests.xl import find, reopen

NEW = {
    "item_j_profit_beginning": "33.333333", "item_j_profit_ending": "25",
    "item_j_loss_beginning": "5", "item_j_loss_ending": "0",
    "item_j_capital_beginning": "12.5", "item_j_capital_ending": "100",
    "liability_nonrecourse_beginning": "1,100", "liability_nonrecourse": "1,900",
    "liability_qualified_nonrecourse_beginning": "2,100", "liability_qualified_nonrecourse": "2,900",
    "liability_recourse_beginning": "7", "liability_recourse": "3,900",
    "item_n_beginning": "(1,500)", "item_n_ending": "20", "box_21": "77",
}


def test_every_new_item_is_read_exactly(tmp_path):
    result = extract_k1(_form_pdf(tmp_path, {**NEW, "final_k1": True, "item_m": "yes", "capital_ending": "0"}))
    assert {k: _value(result, k) for k in NEW} == NEW
    assert [_value(result, k) for k in ("final_k1", "amended_k1", "item_m", "capital_ending")] == ["Yes", "No", "Yes", "0"]
    assert not [w for w in result.warnings if w.startswith((*NEW, "final_k1", "amended_k1", "item_m", "unplaced"))]


def test_an_empty_form_has_none_of_them(tmp_path):
    result = extract_k1(_form_pdf(tmp_path, {}))
    assert [k for k in NEW if _value(result, k) or _warnings(result, k)] == []
    assert _value(result, "item_m") == "" and _warnings(result, "item_m") == []


def test_typed_into_the_form_fields(tmp_path):
    typed = {k.replace("item_j_profit_", "item_j_"): v for k, v in NEW.items()}
    with open(os.path.join(PDF_DIR, gen.IRS_2025_FORM), "rb") as f:
        data = gen.build_fillable_2025_form(f.read(), typed)
    (tmp_path / "typed.pdf").write_bytes(data)
    result = extract_k1(str(tmp_path / "typed.pdf"))
    assert {k: _value(result, k) for k in NEW} == NEW


def test_the_older_layout_has_none_of_them_and_says_nothing():
    for name in ("drake.pdf", "multi_partner.pdf"):
        for result in extract_all_k1s(os.path.join(PDF_DIR, name)):
            assert [k for k in (*NEW, "final_k1", "amended_k1", "item_m") if _value(result, k)] == []
            assert result.warnings == []


def test_a_scan_has_none_of_them(tmp_path):
    (tmp_path / "scan.pdf").write_bytes(pdf([SCAN]))
    result = extract_k1(str(tmp_path / "scan.pdf"))
    assert [k for k in (*NEW, "final_k1", "amended_k1", "item_m", "tax_year") if _value(result, k)] == []


# ---------------------------------------------------------------------- Item J

@pytest.mark.parametrize("text", ["VARIOUS", "33 1/3", "12.5.1", "See", "1,234"])
def test_an_unclear_percentage_is_blank_with_a_warning(tmp_path, text):
    result = extract_k1(_form_pdf(tmp_path, {"item_j_loss_ending": text}))
    assert (_value(result, "item_j_loss_ending"), result.fields["item_j_loss_ending"].confidence) == ("", "low")
    assert text in _warnings(result, "item_j_loss_ending")[0]


def test_a_percentage_between_two_rows_is_not_guessed(tmp_path):
    result = extract_k1(_form_pdf(tmp_path, {"text": [(150, 792 - 460, 7, "44.4")]}))
    rows = ("item_j_profit_beginning", "item_j_loss_beginning")
    assert all(_value(result, k) in ("", "44.4") for k in rows)
    assert [k for k in rows if _warnings(result, k)] or _value(result, rows[0]) == "44.4"


def test_more_than_100_percent_is_flagged(tmp_path):
    result = extract_k1(_form_pdf(tmp_path, {"item_j_profit_ending": "150"}))
    assert result.fields["item_j_profit_ending"].confidence == "low" and _warnings(result, "item_j_profit_ending")


# ------------------------------------------------------------------ checkboxes

def test_both_answers_to_item_m_are_not_guessed(tmp_path):
    result = extract_k1(_form_pdf(tmp_path, {"item_m_yes": True, "item_m_no": True}))
    assert _value(result, "item_m") == "" and "both" in _warnings(result, "item_m")[0]


def test_a_mark_beside_a_box_is_not_taken_for_a_tick(tmp_path):
    result = extract_k1(_form_pdf(tmp_path, {"text": [(317, 792 - 46, 8, "X")]}))
    assert _value(result, "final_k1") == "" and len(_warnings(result, "final_k1")) == 1


def test_a_tick_is_never_read_as_the_number_4(tmp_path):
    """The letter behind a tick in the check-mark font is a 4."""
    result = extract_k1(_form_pdf(tmp_path, {"item_m": "no", "final_k1": True, "amended_k1": True}))
    assert not [w for w in result.warnings if " 4" in w]
    assert not [k for k, fv in result.fields.items() if not isinstance(fv, list) and fv.value == "4"]


# -------------------------------------------------------------------- tax year

@pytest.mark.parametrize("above", ["Printed March 3, 2026", "2026", "Received 2026-03-03", "2023 2024"])
def test_a_date_above_the_title_is_not_the_tax_year(tmp_path, above):
    lines = [(36, 12, above)] + gen.k1_page(gen.MULTI_PARTNER[0])
    (tmp_path / "k1.pdf").write_bytes(gen.build_pdf([lines]))
    result = extract_k1(str(tmp_path / "k1.pdf"))
    assert result.tax_year == _value(result, "tax_year") == "2024"
    result = extract_k1(_form_pdf(tmp_path, {"text": [(200, 780, 8, above)]}))
    assert result.tax_year == "2025"


def _year(*lines):
    return find_tax_year([w for i, text in enumerate(lines) for w in make_line(text, 36, 10 + 20 * i)])


def test_an_unclear_tax_year_is_blank_with_a_reason():
    assert _year("Schedule K-1", "For calendar year 2024, or tax year")[0] == "2024"
    year, _, problem = _year("Schedule K-1 (Form 1065) 2024", "For calendar year 2025")
    assert year == "" and "2024 and 2025" in problem
    year, _, problem = _year("March 3, 2026 Schedule K-1 (Form 1065)")
    assert year == "" and "2026" in problem
    assert _year("Schedule K-1 (Form 1065)")[0] == "" and "not found" in _year("Schedule K-1 (Form 1065)")[2]


def test_the_tax_year_can_be_corrected_and_undone(client):  # noqa: F811
    (row,) = read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")))
    edit = lambda text: client.post("/edit", json={"file_id": row["file_id"], "field_key": "tax_year", "value": text})  # noqa: E731
    for bad in ("20255", "last year", "1825", "202"):
        assert edit(bad).status_code == 400
    assert edit("2024").status_code == 200
    (now,) = client.get("/preview").json
    assert now["tax_year"] == "2024" and now["fields"]["tax_year"]["original"] == "2025"
    client.post("/undo", json={"file_id": row["file_id"]})
    assert client.get("/preview").json[0]["tax_year"] == "2025"
    edit("")
    assert client.get("/preview").json[0]["tax_year"] == "unknown"


# ----------------------------------------------------------------------- Excel

def test_the_new_items_are_in_the_export(tmp_path):
    result = extract_k1(_form_pdf(tmp_path, {**NEW, "item_m": "yes"}))
    ws = reopen([result], "sheet", Choice("all"))["K-1s"]
    assert find(ws, "Item J").value == 33.333333 and find(ws, "Item J").number_format == 'General"%"'
    assert [find(ws, "Item K1", nth=i).value for i in range(6)] == [1100, 1900, 2100, 2900, 7, 3900]
    assert [find(ws, "Item N", nth=i).value for i in range(2)] == [-1500, 20]
    assert find(ws, "Box 21").value == 77 and find(ws, "Item M").value == "Yes"


# ------------------------------------------------------- printed out of place

@pytest.mark.parametrize("dx, dy", [(0, d) for d in range(-5, 6)] + [(-25, 0), (-60, 2), (4, -2), (8, 0)])
def test_a_shifted_print_is_read_right_or_named(tmp_path, dx, dy):
    """Software often prints a few points off. Values may be blank then, never wrong or dropped."""
    values = {k: str(111 + 7 * i) if not k.startswith("item_j") else f"{11 + 7 * i}.5" for i, k in enumerate(NEW) if k != "box_21"}
    text = []
    for key, value in values.items():
        _, x1, top, bottom = gen.FORM_2025_LEFT_BOXES[key]
        text.append((x1 - 2 - gen._helv_width(value, 8) + dx, gen.FORM_H - gen._baseline_for(top, bottom, 8) - dy, 8, value))
    result = extract_k1(_form_pdf(tmp_path, {"text": text}))
    for key, value in values.items():
        assert _value(result, key) in ("", value), (key, _value(result, key))
        assert _value(result, key) or any(value in w for w in result.warnings), key


def test_a_percentage_above_or_below_the_table_is_named(tmp_path):
    for y in (442, 486):
        result = extract_k1(_form_pdf(tmp_path, {"text": [(150, 792 - y, 7, "44.4")]}))
        assert any("44.4" in w for w in result.warnings), y


def _drawn(tmp_path, *shapes):
    """The 2025 form with extra strokes: each shape is a list of (x, top) points."""
    with open(os.path.join(PDF_DIR, gen.IRS_2025_FORM), "rb") as f:
        blank = f.read()
    lines = [" ".join(f"{x:g} {gen.FORM_H - top:g} {'l' if i else 'm'}" for i, (x, top) in enumerate(points)) + " S"
             for points in shapes]
    plain, path = gen.form_2025_ops, tmp_path / "drawn.pdf"
    gen.form_2025_ops = lambda values: plain(values) + "\nq 1 w " + "\n".join(lines) + " Q"
    try:
        path.write_bytes(gen.build_flattened_2025_form(blank, {"capital_ending": "5,000"}))
    finally:
        gen.form_2025_ops = plain
    return extract_k1(str(path))


FINAL, AMENDED, M_YES = (324, 38, 332, 46), (403.2, 38, 411.2, 46), (57.6, 710, 65.6, 718)


@pytest.mark.parametrize("grow", [-2, -1, -0.5, 0, 0.5, 1, 1.5, 2, 3])
def test_a_drawn_x_is_a_tick_whatever_its_size(tmp_path, grow):
    """Once read as "No": an X from corner to corner was taken for the box's own outline."""
    def x(box):
        x0, top, x1, bottom = box[0] - grow, box[1] - grow, box[2] + grow, box[3] + grow
        return [(x0, top), (x1, bottom)], [(x0, bottom), (x1, top)]
    result = _drawn(tmp_path, *x(FINAL), *x(AMENDED), *x(M_YES))
    assert [_value(result, k) for k in ("final_k1", "amended_k1", "item_m")] == ["Yes"] * 3


@pytest.mark.parametrize("points", [
    [(325, 42), (328, 46), (345, 24)],          # a tick that swings far out of the box
    [(300, 60), (360, 25)],                     # a long stroke across it
])
def test_ink_across_a_box_is_never_read_as_no(tmp_path, points):
    result = _drawn(tmp_path, points)
    assert _value(result, "final_k1") == "Yes" or not _value(result, "final_k1") and _warnings(result, "final_k1")


def test_ink_beside_the_boxes_changes_nothing(tmp_path):
    result = _drawn(tmp_path, [(30, 36), (590, 36)], [(345, 30), (350, 60)])
    assert [_value(result, k) for k in ("final_k1", "amended_k1")] == ["No", "No"]


@pytest.mark.parametrize("amounts", [("111", "222"), ("11,100", "22,200")])
def test_item_n_printed_a_row_too_low_is_not_read_into_the_next_row(tmp_path, amounts):
    text = []
    for key, amount in zip(("item_n_beginning", "item_n_ending"), amounts, strict=True):
        _, x1, top, bottom = gen.FORM_2025_LEFT_BOXES[key]
        text.append((x1 - 2 - gen._helv_width(amount, 8), gen.FORM_H - gen._baseline_for(top, bottom, 8) - 12, 8, amount))
    result = extract_k1(_form_pdf(tmp_path, {"text": text}))
    for key in ("item_n_beginning", "item_n_ending"):
        assert _value(result, key) == "" and _warnings(result, key)


def _with_note(tmp_path, width):
    """A typed note (annotation) "X", centred on the Final K-1 box of the blank 2025 form."""
    with open(os.path.join(PDF_DIR, gen.IRS_2025_FORM), "rb") as f:
        data = gen.build_flattened_2025_form(f.read(), {})
    trailer = data[data.rindex(b"trailer"):data.rindex(b"startxref")]
    number = lambda pattern, text: int(re.search(pattern, text).group(1))  # noqa: E731
    size, last = number(rb"/Size (\d+)", trailer), number(rb"startxref\s+(\d+)", data[data.rindex(b"startxref"):])
    catalog = gen._obj_body(data, number(rb"/Root (\d+) 0 R", trailer))
    page = number(rb"/Kids\s*\[(\d+) 0 R\]", gen._obj_body(data, number(rb"/Pages (\d+) 0 R", catalog)))
    start = data.rindex(b"\n%d 0 obj\n" % page)
    body = data[start:data.index(b"endobj", start)].split(b"obj\n", 1)[1].strip()
    note = (b"<< /Type /Annot /Subtype /FreeText /Rect [%f %d %f %d] /Contents (X) /DA (/Helv 9 Tf 0 g) >>"
            % (328 - width / 2, gen.FORM_H - 49, 328 + width / 2, gen.FORM_H - 35))
    out, offsets = bytearray(data), []
    for num, content in ((size, note), (page, body[:-2] + b"/Annots [%d 0 R]>>" % size)):
        offsets.append((num, len(out)))
        out += b"%d 0 obj\n" % num + content + b"\nendobj\n"
    table = len(out)
    trailer = re.sub(rb"/Prev \d+", b"/Prev %d" % last, trailer.replace(b"/Size %d" % size, b"/Size %d" % (size + 1)))
    out += b"xref\n" + b"".join(b"%d 1\n%010d 00000 n \n" % o for o in offsets) + trailer
    out += b"startxref\n%d\n%%%%EOF\n" % table
    path = tmp_path / "note.pdf"
    path.write_bytes(out)
    return str(path)


@pytest.mark.parametrize("width", [12, 60, 100, 250])
def test_a_note_typed_on_a_box_is_not_an_empty_box(tmp_path, width):
    result = extract_k1(_with_note(tmp_path, width))
    assert _value(result, "final_k1") == "" and len(_warnings(result, "final_k1")) == 1


@pytest.mark.parametrize("mark", ["\\225", "v", "/", "*", "Y", "+", "-", "4"])
def test_any_character_in_a_box_keeps_it_from_being_empty(tmp_path, mark):
    result = extract_k1(_form_pdf(tmp_path, {"text": [(326, gen.FORM_H - 45, 9, mark)]}))
    if "\\" in mark:
        result = _shape(tmp_path, "BT /helv 10 Tf 0 g 325.5 747 Td (\\225) Tj ET")
    assert _value(result, "final_k1") == "" and len(_warnings(result, "final_k1")) == 1


@pytest.mark.parametrize("points", [
    [(325, 33), (328, 37), (334, 28)], [(333, 38), (340, 46)], [(324, 31), (332, 39)]])
def test_a_stroke_right_beside_a_box_is_not_ignored(tmp_path, points):
    result = _drawn(tmp_path, points)
    assert _value(result, "final_k1") == "" and len(_warnings(result, "final_k1")) == 1


def test_a_letter_as_large_as_the_box_is_not_the_box(tmp_path):
    for x in (324, 324.5, 325, 325.5, 326):
        result = extract_k1(_form_pdf(tmp_path, {"text": [(x, gen.FORM_H - 45, 9, "Y")]}))
        assert _value(result, "final_k1") == "" and len(_warnings(result, "final_k1")) == 1


def _shape(tmp_path, operators):
    plain = gen.form_2025_ops
    gen.form_2025_ops = lambda values: plain(values) + "\nq " + operators + " Q"
    try:
        return extract_k1(_form_pdf(tmp_path, {}))
    finally:
        gen.form_2025_ops = plain


@pytest.mark.parametrize("w, h", [(5, 3), (3, 3), (6, 6), (7, 2)])
def test_a_filled_mark_in_a_box_keeps_it_from_being_empty(tmp_path, w, h):
    result = _shape(tmp_path, f"0 g {328 - w / 2} {gen.FORM_H - 42 - h / 2} {w} {h} re f")
    assert _value(result, "final_k1") == "Yes" or not _value(result, "final_k1") and _warnings(result, "final_k1")


def test_liabilities_printed_two_rows_too_high_do_not_vanish(tmp_path):
    text = []
    for key, amount in (("liability_nonrecourse_beginning", "1101"), ("liability_qualified_nonrecourse_beginning", "2101")):
        _, x1, top, bottom = gen.FORM_2025_LEFT_BOXES[key]
        text.append((x1 - 2 - gen._helv_width(amount, 8), gen.FORM_H - gen._baseline_for(top, bottom, 8) + 24, 8, amount))
    result = extract_k1(_form_pdf(tmp_path, {"text": text}))
    assert any("1101" in w for w in result.warnings)
