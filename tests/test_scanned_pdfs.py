"""A scan has no text to read. It must say so, and never look finished."""
import io

import pytest
from openpyxl import load_workbook

import app as app_module
from extractor.orchestrator import extract_all_k1s
from form_labels import review_notes
from tests.fake_scans import BLANK, FULL_PAGE, SCAN, pdf
from tests.js_app import k1 as k1_row, needs_node, run_app, value
from tests.pdfs.generate_fixtures import MULTI_PARTNER, k1_page
from tests.test_client_files import client, read as read_in_app, temp_root, upload  # noqa: F401

SAYS = "This looks like a scan. Enter it by hand."
ALPHA, BRAVO = ((k1_page(p), None, b"") for p in MULTI_PARTNER[:2])
LETTER = ([(36, 60, "Dear Partner, your K-1 is enclosed.")], None, b"")


def read(tmp_path, *pages):
    path = tmp_path / "k1.pdf"
    path.write_bytes(pdf(pages))
    return extract_all_k1s(str(path))


def messages(result):
    return [n["message"] for n in review_notes(result.warnings, result.fields)]


def has_values(result):
    return any(v.value for fv in result.fields.values() for v in (fv if isinstance(fv, list) else [fv]))


@pytest.mark.parametrize("pages", [
    [SCAN], [SCAN, SCAN, SCAN], [SCAN, BLANK], [BLANK],
    [([(36, 770, "Scanned by Test Scanner 2025-01-05 page 1")], FULL_PAGE, b"")],
    [([(250, 770, "1")], None, b"100 100 m 200 200 300 100 400 300 c S")],
    [([], (0, 396, 612, 396), b"q 612 0 0 396 0 0 cm /Im1 Do Q")]],
    ids=["one page", "three pages", "with a blank page", "nothing at all", "scanner stamp", "outlines", "strips"])
def test_a_pdf_without_readable_text_says_it_looks_like_a_scan(tmp_path, pages):
    [k1] = read(tmp_path, *pages)
    assert messages(k1)[0].startswith(SAYS)
    assert len(messages(k1)) == 1       # one clear message, not a list of missing items
    assert not has_values(k1)


def test_a_scanned_page_among_real_k1s_is_named(tmp_path):
    results = read(tmp_path, ALPHA, SCAN, BRAVO)
    assert [r.partner_name for r in results] == ["Test Partner Alpha", "Test Partner Bravo"]
    [message] = messages(results[0])
    assert message.startswith("Page 2 looks like a scan") and "by hand" in message
    assert messages(results[1]) == []


def test_blank_back_pages_are_quiet(tmp_path):
    results = read(tmp_path, ALPHA, BLANK, BRAVO, BLANK)
    assert [messages(r) for r in results] == [[], []]


TEXT = k1_page(MULTI_PARTNER[0])
MARGINS = (40, 60, 532, 672)


def read_bytes(tmp_path, data):
    path = tmp_path / "k1.pdf"
    path.write_bytes(data)
    return extract_all_k1s(str(path))


@pytest.mark.parametrize("picture", [FULL_PAGE, MARGINS, (0, 396, 612, 396)], ids=["full", "margins", "half"])
def test_invisible_text_on_a_scan_is_flagged(tmp_path, picture):
    [k1] = read_bytes(tmp_path, pdf([(TEXT, picture, b"")], first=b"3 Tr"))
    assert k1.fields["box_1"].value == "11,111"
    assert any("scan" in m and "Check every value" in m for m in messages(k1))


def test_text_hidden_behind_a_scan_is_flagged(tmp_path):
    x, y, w, h = MARGINS
    [k1] = read(tmp_path, (TEXT, None, f"q {w} 0 0 {h} {x} {y} cm /Im1 Do Q".encode()))
    assert any("scan" in m and "Check every value" in m for m in messages(k1))


@pytest.mark.parametrize("picture", [FULL_PAGE, (20, 20, 572, 752)])
def test_a_background_picture_does_not_make_a_scan(tmp_path, picture):
    [k1] = read(tmp_path, (TEXT, picture, b""))
    assert messages(k1) == []


@pytest.mark.parametrize("white", [b"1 g 0 0 612 792 re f", b"1 1 1 rg 0 0 612 792 re f", b"0 0 0 0 k 0 0 612 792 re f"])
def test_a_blank_page_painted_white_is_quiet(tmp_path, white):
    results = read(tmp_path, ALPHA, ([], None, white), BRAVO, ([], None, white))
    assert [messages(r) for r in results] == [[], []]


FAX = ([(20, 10 + 12 * i, "FAX 2025-01-05 from Test Office to Test Partner page 1 of 1") for i in range(3)], FULL_PAGE, b"")
BATES = ([(400, 770, "TEST 000123")], (0, 400, 612, 370), b"")


@pytest.mark.parametrize("pages", [[LETTER, SCAN], [FAX], [BATES], [LETTER, FAX]],
                         ids=["letter first", "fax header", "smaller picture", "letter and fax"])
def test_an_unread_scan_always_says_enter_it_by_hand(tmp_path, pages):
    [k1] = read(tmp_path, *pages)
    assert not has_values(k1)
    assert messages(k1)[0].startswith(SAYS)
    assert k1.warnings[0].startswith("scan: This looks like a scan.")       # opens every box on the screen
    if len(pages) == 2:
        assert "Page 2" in messages(k1)[0]


def test_every_k1_tab_of_a_scan_says_so(tmp_path):
    client_app = app_module.app.test_client()
    ids = upload(client_app, pdf([SCAN]))
    read_in_app(client_app, ids)
    wb = load_workbook(io.BytesIO(client_app.get("/export?layout=tabs").data))
    client_app.post("/reset")
    tabs = [ws for ws in wb if ws.title not in ("Overview", "Warnings")]
    assert len(tabs) == 1 and SAYS in str([c.value for r in tabs[0].iter_rows(max_row=6) for c in r])


def test_a_logo_does_not_make_a_scan(tmp_path):
    [k1] = read(tmp_path, (k1_page(MULTI_PARTNER[0]), (450, 700, 100, 60), b""))
    assert messages(k1) == []


def test_text_without_letters_the_app_can_read_is_a_scan(tmp_path, monkeypatch):
    import extractor.scans as scans
    words = [{"text": f"(cid:{i})(cid:7)"} for i in range(60)]
    assert scans.readable_words(words) == 0


def test_a_scan_never_looks_finished(client):  # noqa: F811
    ids = upload(client, pdf([SCAN]))
    assert read_in_app(client, ids)[ids[0]] == "warning"
    for key in ("partner_name", "partner_ein", "partnership_name", "partnership_ein", "partner_type", "entity_type",
                "box_1"):
        assert client.post("/edit", json={"file_id": ids[0], "field_key": key, "value": "1"}).status_code == 200
    [row] = client.get("/preview").get_json()
    assert [n["message"] for n in row["notes"]][0].startswith(SAYS)
    wb = load_workbook(io.BytesIO(client.get("/export?layout=tabs").data))
    assert "Check" in [c.value for c in wb["Overview"][4]] + [c.value for c in wb["Overview"][5]]
    assert SAYS in str([c.value for r in wb["Warnings"] for c in r])


@needs_node
def test_a_scan_opens_with_every_box_ready_to_fill_in():
    fields = {"box_1": value("", "not_found"), "box_2": value("5", corrected=True)}
    row = k1_row(fields=fields, notes=[(None, SAYS)], warnings=["scan: " + SAYS])
    out = run_app([row])
    assert SAYS in out["detailText"]
    assert "Needs review" in out["list"][0]["text"]
    assert {"box_1", "box_2", "box_20"} <= set(out["fields"])
    plain = run_app([k1_row(fields=fields)])
    assert "box_1" not in plain["fields"]


def test_a_page_with_only_a_stamp_is_not_blank():
    from types import SimpleNamespace
    from extractor.scans import SCAN as LOOKS_SCANNED, page_look
    page = SimpleNamespace(width=612, height=792, images=[], curves=[], lines=[], rects=[],
                           annots=[{"data": {}}])
    assert page_look(page, []) == LOOKS_SCANNED


@pytest.mark.parametrize("pages", [
    [([(300, 770, "TEST-000123 2026-03-05")], FULL_PAGE, b"")],
    [([(36, 60, "March 5, 2026"), (36, 90, "Dear Partner, your K-1 is enclosed.")], None, b""), SCAN]],
    ids=["stamp", "letter"])
def test_a_scan_has_no_tax_year(tmp_path, pages):
    [k1] = read(tmp_path, *pages)
    assert k1.tax_year == "unknown"


def test_invisible_text_in_its_own_layer_is_found():
    """OCRmyPDF keeps the recognised text in a form object; a page number may be printed on top."""
    from types import SimpleNamespace
    from extractor.scans import RECOGNISED, page_look

    def stream(data, **attrs):
        return SimpleNamespace(get_data=lambda: data, attrs=attrs)
    layer = stream(b"BT 3 Tr (Schedule) Tj ET", Subtype="/Form")
    page = SimpleNamespace(
        width=612, height=792, curves=[], lines=[], rects=[], annots=[],
        images=[{"x0": 0, "x1": 612, "top": 0, "bottom": 792}],
        page_obj=SimpleNamespace(contents=[stream(b"/Im1 Do /Fm1 Do BT (12) Tj ET")],
                                 resources={"XObject": {"Fm1": layer}}))
    assert page_look(page, [{"text": "word"}] * 50) == RECOGNISED
