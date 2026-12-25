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


def test_a_scanned_k1_behind_a_letter_is_named(tmp_path):
    [k1] = read(tmp_path, LETTER, SCAN)
    assert any("Page 2 looks like a scan" in m for m in messages(k1))
    assert not has_values(k1)


def test_blank_back_pages_are_quiet(tmp_path):
    results = read(tmp_path, ALPHA, BLANK, BRAVO, BLANK)
    assert [messages(r) for r in results] == [[], []]


def test_text_recognised_on_a_scan_is_flagged(tmp_path):
    [k1] = read(tmp_path, (k1_page(MULTI_PARTNER[0]), FULL_PAGE, b""))
    assert k1.fields["box_1"].value == "11,111"
    assert any("scan" in m and "Check every value" in m for m in messages(k1))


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
