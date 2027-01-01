"""Save my work and open it again. An opened file is untrusted: all of it or nothing."""
import json
import os

import pytest

import app as app_module
import saved_work
from tests.js_app import run_app
from tests.test_page_view import client, fixture, read  # noqa: F401  (client is a fixture)


def preview(client):  # noqa: F811
    return client.get("/preview").json


def post(client, data):  # noqa: F811
    return client.post("/open", data=data if isinstance(data, bytes) else json.dumps(data).encode(),
                       content_type="application/octet-stream")


@pytest.fixture
def work(client):  # noqa: F811
    """A batch with a correction, a code, a reviewed mark and an unreadable PDF, and its saved file."""
    rows = read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")), ("all.pdf", fixture("multi_partner.pdf")),
                ("bad.pdf", b"not a pdf"))
    first, second = rows[0]["file_id"], rows[1]["file_id"]
    client.post("/edit", json={"file_id": first, "field_key": "box_1", "value": "=1+1"})
    client.post("/edit", json={"file_id": first, "field_key": "tax_year", "value": "2024"})
    client.post("/reviewed", json={"file_id": second, "reviewed": True})
    return client.get("/save").data


def _plain(rows):
    hide = ("file_id", "errors", "pages", "source_file", "form_page", "pages_used")
    def strip(v):
        if isinstance(v, dict):
            return {k: strip(x) for k, x in v.items() if k not in ("page", "box")}
        return [strip(x) for x in v] if isinstance(v, list) else v
    return [strip({k: v for k, v in r.items() if k not in hide}) for r in rows]


def test_everything_comes_back(client, work):  # noqa: F811
    before = preview(client)
    exported = client.get("/export").status_code
    client.post("/reset")
    assert preview(client) == []
    assert post(client, work).status_code == 200
    after = preview(client)
    assert _plain(after) == _plain(before) and len(after) == 5 and exported == 200
    assert not {r["file_id"] for r in before} & {r["file_id"] for r in after}
    assert after[0]["fields"]["box_1"]["value"] == "=1+1" and after[1]["reviewed"]
    assert all(not r["pages"] for r in after)
    assert client.get("/export").status_code == 200
    # Undo still works, on the right K-1, and so does saving again.
    client.post("/undo", json={"file_id": after[0]["file_id"]})
    client.post("/undo", json={"file_id": after[0]["file_id"]})
    now = preview(client)[0]
    assert now["tax_year"] == "2025" and now["fields"]["box_1"]["value"] != "=1+1" and not now["can_undo"]
    assert post(client, client.get("/save").data).status_code == 200


def test_the_file_has_no_pdf_picture_or_path(client, work):  # noqa: F811
    text = work.decode("utf-8")
    data = json.loads(text)
    assert data["format"] == 1 and data["files"] == ["demo.pdf", "all.pdf", "bad.pdf"]
    assert "%PDF" not in text and "uploads" not in text and "\\\\" not in text
    for upload in app_module._sessions.values():
        for u in upload["uploads"].values():
            assert os.path.basename(os.path.dirname(u["path"])) not in text
    assert set(data["k1s"][0]) == {"file", "form", "vendor", "calibrated", "reviewed", "error", "fields", "as_read",
                                   "warnings", "history"}


def test_start_over_forgets_opened_work(client, work, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.chdir(tmp_path)
    post(client, work)
    client.post("/reset")
    assert preview(client) == [] and client.get("/save").status_code == 400
    assert os.listdir(tmp_path) == []


def _set(path, value):
    def change(data):
        *way, last = path
        for step in way:
            data = data[step]
        if value is KeyError:
            del data[last]
        else:
            data[last] = value
    return change


K = ("k1s", 0)
BOX = (*K, "fields", "box_1")
BAD = {
    "other app": _set(["app"], "x"), "newer": _set(["format"], 2), "format text": _set(["format"], "1"),
    "format true": _set(["format"], True), "extra key": _set(["path"], "C:/x"), "no k1s": _set(["k1s"], []),
    "k1s object": _set(["k1s"], {}), "file number": _set([*K, "file"], 9), "negative file": _set([*K, "file"], -1),
    "file true": _set([*K, "file"], True), "form": _set([*K, "form"], "1041"), "form list": _set([*K, "form"], []),
    "error": _set([*K, "error"], "C:/secret"), "reviewed text": _set([*K, "reviewed"], "yes"),
    "missing field": _set(BOX, KeyError), "extra field": _set([*K, "fields", "box_99"], {}),
    "number value": _set([*BOX, "value"], 5), "null value": _set([*BOX, "value"], None),
    "long value": _set([*BOX, "value"], "9" * 30000), "confidence": _set([*BOX, "confidence"], "sure"),
    "confidence list": _set([*BOX, "confidence"], []), "extra in value": _set([*BOX, "page"], 1),
    "codes in an amount box": _set(BOX, []), "code": _set([*K, "fields", "box_20"], [{"code": "", "value": "1",
                                                          "confidence": "high", "corrected": False}]),
    "code not an object": _set([*K, "fields", "box_20"], ["A"]), "year": _set([*K, "fields", "tax_year", "value"], "<b>"),
    "warning": _set([*K, "warnings"], [1]), "warnings text": _set([*K, "warnings"], "abc"),
    "history field": _set([*K, "history", 0, "field"], "nope"), "history value": _set([*K, "history", 0, "value"], "1"),
    "half a character": _set([*BOX, "value"], "\ud800"), "unused name": _set(["files"], ["a", "b", "c", "d"]),
    "name": _set(["files", 0], 1), "as_read": _set([*K, "as_read"], {}),
}


@pytest.mark.parametrize("name", BAD)
def test_a_changed_file_is_refused_whole(client, work, name):  # noqa: F811
    before = client.get("/preview").data
    data = json.loads(work)
    BAD[name](data)
    resp = post(client, data)
    assert resp.status_code == 400 and resp.json["error"].endswith("Nothing was opened.")
    assert client.get("/preview").data == before


@pytest.mark.parametrize("data", [b"", b"{", b"[]", b"null", b"\xff\xfe", b"%PDF-1.4", b"[" * 200000, b'{"app":NaN}',
                                  b'{"app":1,"app":1}', b"1" * 6000],
                         ids=range(10))
def test_something_else_is_refused(client, work, data):  # noqa: F811
    before = client.get("/preview").data
    assert post(client, data).status_code == 400
    assert client.get("/preview").data == before


def test_a_file_that_is_too_large_is_refused_unread(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(saved_work, "MAX_SIZE", 100)
    resp = post(client, b" " * 101)
    assert resp.status_code == 400 and "too large" in resp.json["error"]


def test_a_value_too_long_to_save_is_refused_on_entry(client):  # noqa: F811
    (row,) = read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")))
    resp = client.post("/edit", json={"file_id": row["file_id"], "field_key": "box_1", "value": "9" * 30000})
    assert resp.status_code == 400
    assert post(client, client.get("/save").data).status_code == 200


# ---------------------------------------------------------------------- screen

def test_opening_on_the_screen(client, work):  # noqa: F811
    post(client, work)
    out = run_app(preview(client), [["openSaved", "x.k1work"]], start=False)
    assert out["screen"] == "review" and "PDFs are not in the file" in out["messages"]["opened-note"]
    back = run_app(preview(client), [["openSaved", "x.k1work"], ["click", "btn-review-back"], ["click", "step-review"]],
                   start=False)
    assert back["screen"] == "review"


def test_a_refused_file_says_why_on_the_upload_screen():
    out = run_app([], [["openSaved", "x.k1work"]], start=False, failing={"/open": 400})
    assert out["screen"] == "upload" and "damaged" in out["messages"]["upload-error"]
    assert out["steps"] == []


def test_saving_by_button_and_keyboard(client):  # noqa: F811
    rows = read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")))
    assert run_app(rows, [["click", "btn-save-work"]])["savesAsked"] == 1
    out = run_app(rows, [["type", "v-box_1", "99"], ["press", {"key": "s", "code": "KeyS", "ctrlKey": True}]])
    assert out["savesAsked"] == 1 and out["posts"][-1]["value"] == "99"


def test_opening_asks_before_it_replaces_corrections(client):  # noqa: F811
    rows = read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")))
    steps = [["edit", "v-box_1", "99"], ["click", "btn-review-back"], ["openSaved", "x.k1work"]]
    asked = run_app(rows, steps)
    assert asked["screen"] == "upload" and asked["dialog"].endswith("That clears the 1 correction you made.")
    assert run_app(rows, [*steps, ["click", "btn-clear"]])["screen"] == "review"


def test_the_screen_says_it_is_not_encrypted():
    with open(os.path.join(os.path.dirname(app_module.__file__), "templates", "index.html"), encoding="utf-8") as f:
        assert "not encrypted" in f.read()
