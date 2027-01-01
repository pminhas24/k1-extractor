"""The three Excel layouts and the field choices, read back from the saved file."""
import io
import re
import zipfile

import pytest
from openpyxl import load_workbook

from excel.workbook_builder import ALL_FIELDS, Choice, build_workbook, build_zip, field_counts, workbook_bytes
from extractor.models import ExtractionResult, FieldValue, MultiCodeField
from tests.test_hand_correction import client  # noqa: F401 (fixture)
from tests.xl import find, is_amber, labels, reopen, table

CHOOSE = "choose"
EVERYTHING = frozenset(ALL_FIELDS)


def _k1(n=1, **kw):
    fields = kw.pop("fields", {"box_1": FieldValue(f"{n},000", "high"), "box_2": FieldValue("", "not_found")})
    return ExtractionResult(**{**dict(
        source_file=f"/tmp/{n}/k1-{n}.pdf", partner_name=f"Test Partner {n}", partner_ein=f"000-11-{n:04d}",
        partnership_name="Test Partnership LLC", partnership_ein="00-1111111", tax_year="2025", vendor="generic",
        pages_used=[0], fields=fields, warnings=[], errors=[]), **kw})


def _choose(*left_out):
    return Choice(CHOOSE, EVERYTHING - set(left_out))


def _open_zip(data):
    archive = zipfile.ZipFile(io.BytesIO(data))
    return {n: load_workbook(io.BytesIO(archive.read(n))) for n in archive.namelist()
            if n != "Summary.xlsx"}      # the totals over all PDFs: see test_more_exports.py


# ------------------------------------------------------------ layouts and batch sizes

@pytest.mark.parametrize("n", [1, 5, 100])
def test_one_sheet_puts_at_most_four_k1s_across_and_continues_below(n):
    ws = reopen([_k1(i) for i in range(1, n + 1)], "sheet")["K-1s"]
    assert ws.max_column == 2 + min(n, 4)
    headers = [r for r in ws.iter_rows(values_only=True) if r[0] == "On the form"]
    names = [v for r in headers for v in r[2:] if v]
    assert names == [f"Test Partner {i}" for i in range(1, n + 1)]
    values = [v for b in range(len(headers)) for c in range(3, ws.max_column + 1)
              if (v := find(ws, "Box 1", c, nth=b).value) is not None]
    assert values == [i * 1000 for i in range(1, n + 1)]
    assert len(ws.row_breaks.brk) == len(headers) - 1


@pytest.mark.parametrize("n", [1, 5, 100])
def test_tabs_layout_has_a_tab_for_each_k1_linked_from_the_overview(n):
    wb = reopen([_k1(i) for i in range(1, n + 1)], "tabs")
    assert wb.sheetnames == ["Overview", *(f"Test Partner {i}" for i in range(1, n + 1)), *(["Totals"] if n > 1 else []), "Warnings"]
    assert find(wb[f"Test Partner {n}"], "Box 1").value == n * 1000
    links = [link.location for link in wb["Overview"]._hyperlinks] or [
        c.hyperlink.location for r in wb["Overview"].iter_rows() for c in r if c.hyperlink]
    assert links == [f"'Test Partner {i}'!A1" for i in range(1, n + 1)]


@pytest.mark.parametrize("n", [1, 5, 100])
def test_files_layout_has_one_workbook_per_pdf(n):
    books = _open_zip(build_zip([_k1(i) for i in range(1, n + 1)]))
    assert list(books) == [f"k1-{i}.xlsx" for i in range(1, n + 1)]
    assert books[f"k1-{n}.xlsx"].sheetnames == [f"Test Partner {n}", "Warnings"]


def test_a_pdf_with_several_k1s_becomes_one_file_with_an_overview():
    same = [_k1(i, source_file="/tmp/x/both.pdf") for i in (1, 2)]
    books = _open_zip(build_zip([*same, _k1(3)]))
    assert books["both.xlsx"].sheetnames == ["Overview", "Test Partner 1", "Test Partner 2", "Warnings"]
    assert len(books) == 2


def _books(layout, results):
    """The saved workbook, or every workbook in the zip."""
    data = _save(layout, Choice("filled"), results)
    return list(_open_zip(data).values()) if layout == "files" else [load_workbook(io.BytesIO(data))]


def _varied_k1s():
    """Values, corrections, warnings, codes, hidden rows, several K-1s in a PDF, an unreadable one."""
    fields = {"box_1": FieldValue("1,000", "high", corrected=True), "box_2": FieldValue("5", "low"),
              "box_20": [MultiCodeField("Z", "12", "high")], "box_5": FieldValue("", "not_found")}
    return [_k1(1, fields=fields, source_file="/tmp/x/both.pdf"), _k1(2, source_file="/tmp/x/both.pdf"),
            *(_k1(i) for i in range(3, 6)), _k1(6, fields={}, errors=["PDF could not be opened"])]


@pytest.mark.parametrize("layout", ["sheet", "tabs", "files"])
def test_every_used_cell_has_a_font_name_and_size(layout):
    sizes = set()
    for wb in _books(layout, _varied_k1s()):
        for ws in wb:
            for cell in (c for row in ws.iter_rows() for c in row if c.value is not None or c.has_style):
                assert cell.font.name == "Calibri", (ws.title, cell.coordinate)
                assert cell.font.size == (16 if cell.coordinate == "A1" else 11), (ws.title, cell.coordinate)
                sizes.add(cell.font.size)
    assert sizes == {11, 16}


@pytest.mark.parametrize("layout", ["sheet", "tabs", "files"])
def test_values_and_status_are_indented_so_they_do_not_touch(layout):
    seen = 0
    for wb in _books(layout, _varied_k1s()):
        for ws in (s for s in wb if s.title not in ("Overview", "Totals", "Warnings")):
            for row in ws.iter_rows(min_row=5):
                if not (row[0].value or "").startswith(("On the form", "Item", "Box")):
                    continue
                values, status = (row[2:], []) if layout == "sheet" else (row[2:3], row[3:4])
                for side, cells in (("right", values), ("left", status)):
                    for cell in (c for c in cells if c.has_style):
                        assert (cell.alignment.horizontal, cell.alignment.indent) == (side, 1), cell.coordinate
                        seen += 1
    assert seen > 50


@pytest.mark.parametrize("layout", ["sheet", "tabs"])
def test_every_sheet_prints_one_page_wide_with_frozen_headers(layout):
    for ws in reopen([_k1(i) for i in range(1, 6)], layout):
        assert ws.sheet_properties.pageSetUpPr.fitToPage
        assert (ws.page_setup.fitToWidth, ws.page_setup.fitToHeight) == (1, 0)
        assert ws.freeze_panes


def test_an_unreadable_pdf_is_never_dropped_silently():
    bad = _k1(2, partner_name="", partnership_name="", partner_ein="", fields={}, errors=["No K-1 pages found in PDF"])
    for wb in (reopen([_k1(1), bad], "sheet"), reopen([_k1(1), bad], "tabs"), _open_zip(build_zip([_k1(1), bad]))["k1-2.xlsx"]):
        (row,) = table(wb["Warnings"])
        assert row[:3] == ["k1-2.pdf", "Not read", "Whole PDF"]
        assert row[3].startswith("No K-1 was found in this PDF.")
    assert ["Could not be read", "Check"] == [table(reopen([_k1(1), bad])["Overview"], "Partner")[1][i] for i in (0, 6)]


# ------------------------------------------------------------------------ statuses

def test_statuses_and_amber():
    fields = {"box_1": FieldValue("1", "not_calibrated"), "box_2": FieldValue("2", "low"),
              "box_3": FieldValue("3", "low", corrected=True), "box_5": FieldValue("", "not_found")}
    ws = reopen([_k1(fields=fields)], choice=Choice("all"))["Test Partner 1"]
    got = {b: (find(ws, b, 4).value, is_amber(find(ws, b)), is_amber(find(ws, b, 4))) for b in ("Box 1", "Box 2", "Box 3", "Box 5")}
    assert got == {"Box 1": ("Read from PDF", False, False), "Box 2": ("Check", True, True),
                   "Box 3": ("Corrected by hand", False, False), "Box 5": (None, False, False)}


def test_a_box_warning_about_no_listed_code_gets_its_own_amber_row():
    fields = {"box_14": [MultiCodeField("A", "5", "high")]}
    ws = reopen([_k1(fields=fields, warnings=["box_14: found 7 with no code letter."])])["Test Partner 1"]
    assert (find(ws, "Box 14", 4).value, find(ws, "Box 14 A", 4).value) == ("Check", "Read from PDF")


# --------------------------------------------------------------------- hidden rows

def _outline_is_collapsed(ws):
    hidden = {i for i, d in ws.row_dimensions.items() if d.hidden}
    assert {i for i, d in ws.row_dimensions.items() if d.outlineLevel} == hidden
    # Excel draws the "+" on the row after each group.
    assert {i for i, d in ws.row_dimensions.items() if d.collapsed} == {i + 1 for i in hidden} - hidden
    assert ws.sheet_format.outlineLevelRow == (1 if hidden else 0) or not hidden
    return hidden


@pytest.mark.parametrize("layout, sheet", [("sheet", "K-1s"), ("tabs", "Test Partner 1")])
def test_empty_fields_are_hidden_in_a_collapsed_group_and_counted(layout, sheet):
    ws = reopen([_k1()], layout)[sheet]
    hidden = _outline_is_collapsed(ws)
    assert ws["A4"].value == f"{len(hidden)} rows are hidden. Click the 2 at the top left to show them."
    assert "Box 2" in labels(ws, hidden=True) and "Liabilities" in labels(ws, hidden=True)
    assert "Box 1" in labels(ws, hidden=False) and "Income" in labels(ws, hidden=False)
    assert set(labels(reopen([_k1()], layout, Choice("all"))[sheet])[4:]) == set(labels(ws)[4:])   # nothing is missing


@pytest.mark.parametrize("layout, sheet", [("sheet", "K-1s"), ("tabs", "Test Partner 1")])
def test_all_fields_hides_nothing(layout, sheet):
    ws = reopen([_k1()], layout, Choice("all"))[sheet]
    assert _outline_is_collapsed(ws) == set()
    assert ws["A4"].value in (None, "")


def test_unticked_fields_are_hidden_with_their_value_and_ticked_empty_ones_show():
    ws = reopen([_k1()], "sheet", _choose("box_1"))["K-1s"]
    assert labels(ws, hidden=True) == ["Box 1"]
    assert find(ws, "Box 1").value == 1000
    assert ws["A4"].value == "1 row is hidden. Click the 2 at the top left to show it."
    assert "Box 2" in labels(ws, hidden=False)


def test_one_sheet_hides_a_row_only_when_it_is_empty_for_every_k1_in_its_block():
    k1s = [_k1(i) for i in range(1, 7)]
    k1s[2].fields["box_5"] = FieldValue("0", "high")      # a printed zero is a value
    ws = reopen(k1s, "sheet")["K-1s"]
    rows = [find(ws, "Box 5", nth=n).row for n in (0, 1)]
    assert [ws.row_dimensions[r].hidden for r in rows] == [False, True]


@pytest.mark.parametrize("layout, sheet", [("sheet", "K-1s"), ("tabs", "Test Partner 1")])
@pytest.mark.parametrize("warning, label", [
    ("low_confidence: box_2", "Box 2"), ("box_14: found 7 with no code letter.", "Box 14"),
    ("capital_account: the totals differ", "Item L")])
def test_a_field_with_a_warning_is_never_hidden(layout, sheet, warning, label):
    choice = Choice(CHOOSE, frozenset({"box_1"}))
    for show in (choice, Choice()):
        wb = reopen([_k1(warnings=[warning])], layout, show)
        assert label in labels(wb[sheet], hidden=False)
        assert label not in labels(wb[sheet], hidden=True)
        assert len(table(wb["Warnings"])) == 1


def test_field_counts_match_the_file():
    k1s = [_k1(warnings=["low_confidence: box_2"])]
    assert field_counts(k1s, "sheet", Choice("all")) == {"shown": 57, "hidden": 0, "left_out": [], "kept": []}
    counts = field_counts(k1s, "tabs", Choice(CHOOSE, frozenset({"box_1", "partnership_ein"})))
    assert counts == {"shown": 3, "hidden": 53, "left_out": ["Item E Partner's SSN or TIN"],
                      "kept": ["Box 2 Net rental real estate income (loss)"]}
    for layout in ("sheet", "tabs", "files"):
        counts = field_counts(k1s, layout, Choice())
        ws = reopen(k1s, "tabs" if layout == "files" else layout).worksheets[0 if layout == "sheet" else 1]
        rows = [x for x in labels(ws, hidden=False) if x and re.match("(Box|Item) |Tax year|Final K-1|Amended K-1", x)]
        assert counts["shown"] == len(rows)


# --------------------------------------------------------------- SSN/TIN and EIN

SSN, EIN = "000-12-3456", "00-7654321"


def _id_everywhere():
    """A K-1 whose numbers also turn up in names, warnings and other boxes."""
    return _k1(partner_name=f"Test Partner {SSN}", partner_ein=SSN, partnership_ein=EIN,
               partnership_name=f"Test LLC {EIN}", source_file=f"/tmp/x/K1 {SSN} {EIN}.pdf",
               fields={"partner_ein": FieldValue(SSN, "low"), "partnership_ein": FieldValue(EIN, "high"),
                       "entity_type": FieldValue("000123456", "high"), "box_1": FieldValue(SSN, "high"),
                       "box_20": [MultiCodeField("Z", f"see {EIN}", "high")]},
               warnings=[f'partner_ein: found "{SSN}", which is not an SSN or EIN.',
                         f"partnership_ein: found {EIN} twice.", f"form_fields: found {SSN} and 007654321 typed."])


def _everything_in(data, name=""):
    """All text in a saved file: every part of every zip in it, and their names."""
    if data[:2] != b"PK":
        return name + "\n" + data.decode("utf-8", "replace")
    archive = zipfile.ZipFile(io.BytesIO(data))
    return "\n".join([name, archive.comment.decode(), *(_everything_in(archive.read(n), n) for n in archive.namelist())])


def _save(layout, choice, k1s):
    return build_zip(k1s, choice) if layout == "files" else workbook_bytes(build_workbook(k1s, layout, choice))


@pytest.mark.parametrize("layout", ["sheet", "tabs", "files"])
@pytest.mark.parametrize("left_out, gone", [
    (("partner_ein",), [SSN]), (("partnership_ein",), [EIN]), (("partner_ein", "partnership_ein"), [SSN, EIN])])
def test_unticked_id_numbers_are_nowhere_in_the_saved_file(layout, left_out, gone):
    text = _everything_in(_save(layout, _choose(*left_out), [_id_everywhere(), _k1(2)]))
    for number in gone:
        assert number not in text and number.replace("-", "") not in text
    for kept in {SSN, EIN} - set(gone):
        assert kept in text         # still in its own row
    # The control: with everything ticked the search does find them.
    full = _everything_in(_save(layout, Choice(), [_id_everywhere(), _k1(2)]))
    assert SSN in full and EIN in full


def test_an_id_number_without_dashes_in_an_amount_box_is_removed_too():
    k1 = _k1(partner_ein=SSN, fields={"box_1": FieldValue(SSN.replace("-", ""), "high"),
                                      "box_2": FieldValue("123456789", "high")})
    ws = reopen([k1], choice=_choose("partner_ein"))["Test Partner 1"]
    assert find(ws, "Box 1").value == "[left out]"
    assert find(ws, "Box 2").value == 123456789      # a real amount stays


@pytest.mark.parametrize("key", ["partner_ein", "partnership_ein"])
@pytest.mark.parametrize("masked, amounts", [
    ("XXX-XX-1234", {"box_1": ("1234", 1234), "box_2": ("12.34", 12.34), "box_3": ("1,234", 1234)}),
    ("***-**-6789", {"box_1": ("6789", 6789), "box_5": ("67.89", 67.89)}),
    ("6789", {"box_1": ("6789", 6789)})])
@pytest.mark.parametrize("layout", ["sheet", "tabs", "files"])
def test_leaving_out_a_masked_number_never_touches_amounts(layout, masked, amounts, key):
    k1 = _k1(partner_name=f"Test Partner {masked}", **{key: masked}, fields={
        **{box: FieldValue(text, "high") for box, (text, _) in amounts.items()},
        "box_20": [MultiCodeField("Z", masked[-4:], "high")]})
    data = _save(layout, _choose(key), [k1, _k1(2)])
    if masked[0] in "X*":
        assert masked not in _everything_in(data)
    wb = next(iter(_open_zip(data).values())) if layout == "files" else load_workbook(io.BytesIO(data))
    ws = next(s for s in wb if s.title not in ("Overview", "Warnings"))
    for box, (_, number) in amounts.items():
        assert find(ws, f"Box {box[4:]}").value == number
    assert find(ws, "Box 20 Z").value == int(masked[-4:])


@pytest.mark.parametrize("written", [
    "000 - 12 - 3456", "000\u201312\u20133456", "000\u00a012\u00a03456", "000  12  3456", "000/12/3456", "000123456"])
@pytest.mark.parametrize("layout", ["sheet", "tabs", "files"])
def test_a_left_out_number_is_found_however_it_is_written(layout, written):
    k1 = _k1(partner_ein=SSN, partner_name=f"Test {written}", partnership_name=f"LLC {written}",
             warnings=[f"form_fields: found {written} typed."])
    names = {k1.source_file: f"K1 {written.replace('/', '-')}.pdf"}
    data = (build_zip([k1], _choose("partner_ein"), names) if layout == "files"
            else workbook_bytes(build_workbook([k1], layout, _choose("partner_ein"), names)))
    assert "3456" not in _everything_in(data)


@pytest.mark.parametrize("zip_code", ["02139-4307", "02139 - 4307"])
@pytest.mark.parametrize("layout", ["sheet", "tabs", "files"])
@pytest.mark.parametrize("picked", ["ticked", "unticked"])
def test_a_zip_code_is_not_taken_for_an_id_number(picked, layout, zip_code):
    k1 = _k1(partner_ein=SSN, partner_name=f"Test {zip_code}",
             warnings=[f"form_fields: found Boston {zip_code} typed."])
    names = {k1.source_file: f"Fund {zip_code}.pdf"}
    choice = _choose("partner_ein") if picked == "unticked" else Choice("all")
    data = (build_zip([k1], choice, names) if layout == "files"
            else workbook_bytes(build_workbook([k1], layout, choice, names)))
    text = _everything_in(data)
    assert f"Test {zip_code}" in text and f"Boston {zip_code}" in text
    assert f"Fund {zip_code}.pdf" in text
    if layout == "files":
        assert list(_open_zip(data)) == [f"Fund {zip_code}.xlsx"]
    assert (SSN in text) == (picked == "ticked")


@pytest.mark.parametrize("typed", ["00012345", "0001234567", "0001A5678", "000:12:3456"])
@pytest.mark.parametrize("layout", ["sheet", "tabs", "files"])
def test_a_left_out_number_with_a_digit_too_few_or_many_is_removed(layout, typed):
    k1 = _k1(partner_ein=typed, partner_name=f"Test {typed}", partnership_name=f"LLC {typed}",
             warnings=[f"form_fields: found {typed} typed."])
    names = {k1.source_file: f"K1 {typed.replace(':', '')}.pdf"}
    data = (build_zip([k1], _choose("partner_ein"), names) if layout == "files"
            else workbook_bytes(build_workbook([k1], layout, _choose("partner_ein"), names)))
    assert typed not in _everything_in(data)


@pytest.mark.parametrize("written", ["00012-3456", "0001-23456"])
def test_names_never_hold_the_k1s_own_number_even_shaped_like_a_zip_code(written):
    k1 = _k1(partner_ein=SSN, partner_name=f"Ann {written}")
    names = {k1.source_file: f"K1 {written}.pdf"}
    books = _open_zip(build_zip([k1], Choice("all"), names))
    assert list(books) == ["K1.xlsx"]
    assert "Ann" in books["K1.xlsx"].sheetnames


@pytest.mark.parametrize("written", ["000-99-8888", "00099-8888", "0009-98888", "0 0 0 9 9 8 8 8 8"])
@pytest.mark.parametrize("key", ["partner_ein", "partnership_ein"])
def test_a_file_never_holds_a_number_from_another_pdf(key, written):
    other = {"partner_ein": "000-99-8888", "partnership_ein": "00-0998888"}[key]
    a = _k1(1, partner_name=f"Ann {written}", partnership_name=f"LLC {written}",
            warnings=[f"form_fields: found {written} typed."])
    b = _k1(2, **{key: other})
    names = {a.source_file: f"K1 {written}.pdf", b.source_file: "B.pdf"}
    for choice in (_choose(key), Choice("all")):
        books = _open_zip(build_zip([a, b], choice, names))
        assert list(books) == ["K1.xlsx", "B.xlsx"]
        assert books["K1.xlsx"].sheetnames == ["Ann", "Warnings"]
    text = _everything_in(build_zip([a, b], _choose(key), names))
    assert written not in text and other not in text


def test_a_left_out_number_keeps_its_warning_without_the_number():
    wb = reopen([_id_everywhere()], choice=_choose("partner_ein"))
    row = next(r for r in table(wb["Warnings"]) if r[2].startswith("Item E"))
    assert row[3] == "This number needs a check against the PDF. It was left out of this file."
    assert "Partner's SSN or TIN" not in [c.value for r in wb["Overview"].iter_rows() for c in r]
    assert "Item E" not in labels(wb.worksheets[1])


# --------------------------------------------------------------- file and tab names

def test_file_and_tab_names_never_hold_an_id_number():
    names = ["K1 000-12-3456.pdf", "000123456.pdf", "K1_000_12_3456_Smith.pdf", "K1 XXX-XX-3456 b.pdf", "Fund XX 2024.pdf"]
    k1s = [_k1(i, source_file=f"/tmp/{i}/x.pdf", partner_name=f"000-12-3456 Partner {i}") for i in range(5)]
    books = _open_zip(build_zip(k1s, names={k.source_file: n for k, n in zip(k1s, names)}))
    assert list(books) == ["K1.xlsx", "K-1.xlsx", "K1__Smith.xlsx", "K1 b.xlsx", "Fund XX 2024.xlsx"]
    for wb in books.values():
        assert not any("3456" in n for n in wb.sheetnames)


def test_file_and_tab_names_are_unique_ignoring_case():
    k1s = [_k1(i, partner_name=n, source_file=f"/tmp/{i}/{f}") for i, (n, f) in enumerate([
        ("Test Partner", "K1.pdf"), ("TEST PARTNER", "k1.PDF"), ("Warnings", "con.pdf"), ("", "K1.pdf"),
        ("A very long partner name that Excel cuts off", "a.pdf"), ("A very long partner name that Excel cuts short", "b.pdf")])]
    tabs = reopen(k1s).sheetnames
    files = list(_open_zip(build_zip(k1s)))
    for names in (tabs, files):
        assert len({n.lower() for n in names}) == len(names)
    assert len(tabs) == 9 and max(map(len, tabs)) <= 31
    assert "con.xlsx" not in files


# ------------------------------------------------------------------------- routes

def _seed(client, *k1s):  # noqa: F811
    from app import _result_to_dict, _sessions
    _sessions["test-session"] = {
        "results": {f"f{i}": _result_to_dict(k) for i, k in enumerate(k1s)}, "status": {}, "corrections": {},
        "uploads": {f"f{i}": {"path": k.source_file, "name": "safe.pdf", "label": f"Müller & Co {i}.pdf"}
                    for i, k in enumerate(k1s)}}


def test_export_route_serves_each_layout_with_the_users_file_names(client):  # noqa: F811
    _seed(client, _k1(1), _k1(2))
    assert load_workbook(io.BytesIO(client.get("/export").data)).sheetnames == ["K-1s", "Totals", "Warnings"]
    wb = load_workbook(io.BytesIO(client.get("/export?layout=tabs").data))
    assert table(wb["Overview"], "Partner")[0][-1] == "Müller & Co 0.pdf"
    resp = client.get("/export?layout=files")
    assert "k1_export.zip" in resp.headers["Content-Disposition"]
    assert list(_open_zip(resp.data)) == ["Müller & Co 0.xlsx", "Müller & Co 1.xlsx"]


def test_export_counts_route_and_bad_choices(client):  # noqa: F811
    _seed(client, _k1(1))
    assert client.get("/export/counts?show=choose&fields=box_1").get_json()["left_out"] == [
        "Item A Partnership's EIN", "Item E Partner's SSN or TIN"]
    for url in ("/export", "/export/counts"):
        for bad in ("layout=pdf", "show=some", "show=choose&fields=box_99"):
            assert client.get(f"{url}?{bad}").status_code == 400
