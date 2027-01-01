"""The PDF beside the values: where each value was read, and the page pictures."""
import io
import os
import time

import pytest
from PIL import Image

import app as app_module
import client_files
import page_images
from app import app as flask_app
from extractor.orchestrator import extract_all_k1s, extract_k1
from tests.fake_scans import SCAN, pdf
from tests.js_app import k1, needs_node, run_app, value
from tests.test_part3_placement import PDF_DIR, _form_pdf, gen


@pytest.fixture
def client():
    app_module._sessions.clear()
    with flask_app.test_client() as client:
        yield client
        client.post("/reset")


def read(client, *pdfs):
    """Upload (name, bytes) pairs, wait, and return /preview."""
    files = [(io.BytesIO(data), name) for name, data in pdfs]
    ids = client.post("/upload", data={"files": files}).json["file_ids"]
    client.post("/extract", json={"file_ids": ids})
    end = time.time() + 30
    while any(s in ("pending", "extracting") for s in client.get("/status").json.values()):
        assert time.time() < end
        time.sleep(0.02)
    return client.get("/preview").json


def fixture(name):
    with open(os.path.join(PDF_DIR, name), "rb") as f:
        return f.read()


def places(result):
    for key, fv in result.fields.items():
        for v in fv if isinstance(fv, list) else [fv]:
            yield key, v


# ------------------------------------------------------------------- positions

def test_each_amount_is_marked_inside_its_own_box_on_the_form(tmp_path):
    values = {k: f"{i + 1},{i + 101}" for i, k in enumerate(gen.FORM_2025_AMOUNT_BOXES)}
    result = extract_k1(_form_pdf(tmp_path, values))
    for key, (top, bottom) in gen.FORM_2025_AMOUNT_BOXES.items():
        fv = result.fields[key]
        x0, y0, x1, y1 = fv.box
        assert fv.page == 1 and top <= (y0 + y1) / 2 <= bottom, key
        assert 331 <= x0 < x1 <= 446 or key == "box_21", key


def test_the_mark_is_on_ink_that_belongs_to_the_value(tmp_path):
    """Positions come from one library and pictures from another: check they agree."""
    path = _form_pdf(tmp_path, {"box_5": "8,000", "capital_ending": "49,450", "box_20": [("Z", "12,000")]})
    empty = _form_pdf(tmp_path, {}, "empty.pdf")
    pictures = {}
    for name, file in (("filled", path), ("empty", empty)):
        page_images.draw(file, {1}, lambda n, pic, form, name=name: pictures.update({name: pic}) or True)
    filled, blank = (Image.open(io.BytesIO(pictures[n][1])).convert("L") for n in ("filled", "empty"))
    scale = filled.width / 612
    for key, fv in places(extract_k1(path)):
        if fv.value in ("8,000", "49,450", "12,000"):      # what is only on the filled form
            box = [round(v * scale) for v in fv.box]
            dark = lambda image: sum(p < 128 for p in image.crop(box).tobytes())  # noqa: E731
            assert dark(filled) > dark(blank) + 50, key


def test_a_field_that_was_not_found_has_no_place():
    for key, fv in places(extract_k1(os.path.join(PDF_DIR, "drake.pdf"))):
        assert bool(fv.box) == bool(fv.value), key
        assert bool(fv.page) == bool(fv.value), key


def test_each_partner_is_marked_on_their_own_page():
    results = extract_all_k1s(os.path.join(PDF_DIR, "multi_partner.pdf"))
    assert [r.fields["box_1"].page for r in results] == [1, 2, 3]
    assert [r.form_page for r in results] == [1, 2, 3]


# -------------------------------------------------------------------- pictures

def test_the_pages_are_served_and_gone_after_start_over(client):
    before = app_module._images.size
    (row,) = read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")))
    assert row["pages"] == [{"number": 1, "is_form": True, "width": 612.0, "height": 792.0, "problem": ""}]
    resp = client.get(f"/page/{row['file_id']}/1")
    assert resp.status_code == 200 and resp.headers["Cache-Control"] == "no-store"
    assert Image.open(io.BytesIO(resp.data)).size == (1224, 1584)
    client.post("/reset")
    assert client.get(f"/page/{row['file_id']}/1").status_code == 404
    assert app_module._images.size == before


def test_a_partner_cannot_open_another_partners_page(client):
    rows = read(client, ("all.pdf", fixture("multi_partner.pdf")))
    assert [[p["number"] for p in r["pages"]] for r in rows] == [[1], [2], [3]]
    assert client.get(f"/page/{rows[0]['file_id']}/1").status_code == 200
    assert client.get(f"/page/{rows[0]['file_id']}/2").status_code == 404


def test_attachment_pages_can_be_opened(client):
    demo = gen.k1_page(gen.MULTI_PARTNER[0])
    (row,) = read(client, ("a.pdf", gen.build_pdf([demo, [(36, 30, "Statement 1"), (36, 60, "Box 20 Z 5,000")]])))
    assert [(p["number"], p["is_form"]) for p in row["pages"]] == [(1, True), (2, False)]
    assert client.get(f"/page/{row['file_id']}/2").status_code == 200


def test_a_scan_is_shown_so_it_can_be_typed_in(client):
    (row,) = read(client, ("scan.pdf", pdf([SCAN])))
    assert client.get(f"/page/{row['file_id']}/1").status_code == 200


def test_a_file_that_is_no_pdf_has_no_pages(client):
    (row,) = read(client, ("bad.pdf", b"not a pdf"))
    assert row["problems"] and row["pages"] == []


def test_nothing_is_written_to_disk(client, monkeypatch):
    opened = []
    real = open
    monkeypatch.setattr(page_images, "open", lambda *a, **k: opened.append(a) or real(*a, **k), raising=False)
    read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")))
    assert [mode for _, mode in opened] == ["rb"]
    left = [f for _, _, files in os.walk(client_files.run_folder()) for f in files]
    assert left == [client_files.MARKER]


def test_a_turned_or_cropped_page_gets_no_marks(client):
    data = fixture("drake.pdf")
    for extra in (b"/Rotate 90 /MediaBox [0 0 612 792]", b"/CropBox [0 0 600 700] /MediaBox [0 0 612 792]"):
        (row,) = read(client, ("t.pdf", data.replace(b"/MediaBox [0 0 612 792]", extra)))
        assert row["pages"]
        assert not [k for k, fv in row["fields"].items() for v in (fv if isinstance(fv, list) else [fv]) if v["box"]]
        client.post("/reset")


def test_the_memory_limit_keeps_form_pages_longest():
    images = page_images.PageImages(limit=100, attachment_limit=50)
    assert images.add("o", "f", 1, ("image/png", b"x" * 40), True)
    assert not images.add("o", "f", 2, ("image/png", b"x" * 20), False)
    assert images.add("o", "g", 1, ("image/png", b"x" * 60), True)
    assert not images.add("o", "h", 1, ("image/png", b"x"), True)
    images.drop("o", "g")
    assert images.size == 40 and images.get("o", "g", 1) is None
    images.drop("o")
    assert images.size == 0


# ---------------------------------------------------------------------- screen

PAGES = [{"number": 1, "is_form": True, "width": 600, "height": 800, "problem": ""},
         {"number": 2, "is_form": False, "width": 600, "height": 800, "problem": ""}]


def _k1(fid="f1", **kw):
    return k1(fid, pages=PAGES, fields={"box_1": value("5,000", page=1, box=[300, 80, 360, 90]),
                                        "box_2": value("7")}, **kw)


@needs_node
def test_choosing_a_value_marks_where_it_was_read():
    out = run_app(preview=[_k1()], steps=[["type", "v-box_1", None], ["settle"]])
    assert out["page"]["src"] == "/page/f1/1"
    assert out["page"]["mark"] == "left:50.00%;top:10.00%;width:10.00%;height:1.25%"


@needs_node
def test_a_value_with_no_known_place_gets_no_mark():
    out = run_app(preview=[_k1()], steps=[["type", "v-box_1", None], ["type", "v-box_2", None], ["settle"]])
    assert out["page"]["mark"] is None and "isn't known" in out["page"]["hint"]


@needs_node
def test_another_k1_never_keeps_the_mark():
    out = run_app(preview=[_k1(), _k1("f2")], steps=[["type", "v-box_1", None], ["settle"], ["click", "k1-f2"]])
    assert out["page"]["src"] == "/page/f2/1" and out["page"]["mark"] is None


@needs_node
def test_pages_zoom_and_hiding():
    out = run_app(preview=[_k1()], steps=[["click", "page-next"], ["click", "zoom-in"]])
    assert out["page"]["label"] == "Page 2, 2 of 2" and out["page"]["src"] == "/page/f1/2"
    assert out["page"]["width"].startswith("width:150%")
    assert not run_app(preview=[_k1()], steps=[["check", "show-pdf", False]])["page"]["shown"]


@pytest.mark.parametrize("box", [b"0 100 612 892", b"50 0 662 792", b"-30 -40 612 792"])
def test_a_page_that_does_not_start_at_zero_gets_no_marks(client, box):
    """The extractor and the picture count from different corners there."""
    data = fixture("drake.pdf").replace(b"/MediaBox [0 0 612 792]", b"/MediaBox [" + box + b"]")
    (row,) = read(client, ("t.pdf", data))
    assert row["pages"]
    assert not [k for k, fv in row["fields"].items() for v in (fv if isinstance(fv, list) else [fv]) if v["box"]]


@pytest.mark.parametrize("box, marks", [
    (b"/MediaBox [0 0 612 792]", True), (b"/MediaBox [50 0 662 792]", False), (b"/MediaBox [0 100 612 892]", False),
    (b"/MediaBox [0 0 612 792] /CropBox [20 100 592 772]", False), (b"/MediaBox [0 0 612 792] /Rotate 90", False)])
def test_a_page_size_set_for_the_whole_pdf_counts_too(client, box, marks):
    """The same boxes as above, but on the parent of the pages, where a page inherits them."""
    data = fixture("drake.pdf").replace(b"/MediaBox [0 0 612 792]", b" " * 23)
    data = data.replace(b"/Type /Pages", b"/Type /Pages " + box)
    (row,) = read(client, ("t.pdf", data))
    found = [k for k, fv in row["fields"].items() for v in (fv if isinstance(fv, list) else [fv]) if v["box"]]
    assert row["pages"] and bool(found) == marks
