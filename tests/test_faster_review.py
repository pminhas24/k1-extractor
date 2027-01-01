"""Ticking K-1s off, undo, the value as it was read, keyboard, search and sort."""
import io

import pytest

import app as app_module
from tests.js_app import k1, needs_node, run_app, value
from tests.test_page_view import client, fixture, read  # noqa: F401  (client is a fixture)


@pytest.fixture
def demo(client):  # noqa: F811
    (row,) = read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")))
    return client, row["file_id"]


def _row(client, fid):  # noqa: F811
    return next(r for r in client.get("/preview").json if r["file_id"] == fid)


def _edit(client, fid, key, text, **kw):  # noqa: F811
    resp = client.post("/edit", json={"file_id": fid, "field_key": key, "value": text, **kw})
    assert resp.status_code == 200, resp.json


def _content(row):
    return {k: row[k] for k in ("fields", "warnings", "notes", "partner_name", "tax_year")}


def test_undo_restores_values_and_warnings_step_by_step(demo):
    client, fid = demo
    states = [_content(_row(client, fid))]
    for key, text, code in (("box_1", "1", None), ("partner_name", "Test Partner Other", None),
                            ("capital_ending", "5", None), ("box_20", "9", "Z"), ("box_20", "7", "AH"), ("box_11", "3", "A")):
        _edit(client, fid, key, text, **({"code": code} if code else {}))
        states.append(_content(_row(client, fid)))
    assert _row(client, fid)["partner_name"] == "Test Partner Other"
    for expected in reversed(states[:-1]):
        assert client.post("/undo", json={"file_id": fid}).status_code == 200
        assert _content(_row(client, fid)) == expected
    assert not _row(client, fid)["can_undo"]
    assert client.post("/undo", json={"file_id": fid}).status_code == 400


def test_the_value_as_read_stays_known(demo):
    client, fid = demo
    _edit(client, fid, "box_1", "1")
    _edit(client, fid, "box_1", "2")
    _edit(client, fid, "box_20", "9", code="Z")
    _edit(client, fid, "box_20", "7", code="AH")
    fields = _row(client, fid)["fields"]
    assert fields["box_1"]["original"] == "31,950"
    assert [mc["original"] for mc in fields["box_20"]] == ["12,000", None]
    assert "original" not in fields["box_2"]


def test_a_refused_edit_changes_nothing(demo):
    client, fid = demo
    before = _content(_row(client, fid))
    assert client.post("/edit", json={"file_id": fid, "field_key": "box_11", "code": "A", "value": ""}).status_code == 400
    assert _content(_row(client, fid)) == before and not _row(client, fid)["can_undo"]


def test_an_edit_or_undo_clears_the_reviewed_mark(demo):
    client, fid = demo
    mark = lambda on: client.post("/reviewed", json={"file_id": fid, "reviewed": on}).status_code  # noqa: E731
    assert mark(True) == 200 and _row(client, fid)["reviewed"]
    _edit(client, fid, "box_1", "1")
    assert not _row(client, fid)["reviewed"]
    mark(True)
    client.post("/undo", json={"file_id": fid})
    assert not _row(client, fid)["reviewed"]
    assert mark("yes") == 400


@pytest.mark.parametrize("url", ["/undo", "/reviewed"])
@pytest.mark.parametrize("body", [None, [], {}, {"file_id": "nope"}, {"file_id": ["x"]}])
def test_bad_requests_are_refused(client, url, body):  # noqa: F811
    assert client.post(url, json=body).status_code in (400, 404)


def test_an_unreadable_pdf_cannot_be_ticked_off(client):  # noqa: F811
    (row,) = read(client, ("bad.pdf", b"no pdf"))
    assert client.post("/reviewed", json={"file_id": row["file_id"], "reviewed": True}).status_code == 400


# ---------------------------------------------------------------------- screen

def _batch():
    return [k1("f1", partner_name="Test Partner Bravo", partnership_name="Test Zulu LP", fields={"box_1": value("1")}),
            k1("f2", partner_name="Test Partner Alpha", partnership_name="Test Yankee LP",
               fields={"box_1": value("2")}, notes=[("box_1", "Check."), (None, "Look.")]),
            k1("f3", partner_name="Test Partner Charlie", partnership_name="Test Yankee LP",
               fields={"box_1": value("3")}, notes=[("box_1", "Check.")])]


def _ids(out):
    return [row["id"] for row in out["list"]]


def _open(out):
    return [row["id"] for row in out["list"] if row["current"]]


@needs_node
def test_progress_and_the_mark():
    out = run_app(preview=_batch(), steps=[["click", "k1-f2"], ["click", "btn-reviewed"]])
    assert out["reviewed"] == "1 of 3 reviewed"
    assert "Reviewed" in out["list"][1]["text"] and out["filters"][1] == "Needs review (1)"
    out = run_app(preview=_batch(), steps=[["click", "btn-reviewed"], ["edit", "v-box_1", "9"]])
    assert out["reviewed"] == "0 of 3 reviewed"


@needs_node
def test_undo_button_and_original_value():
    out = run_app(preview=_batch(), steps=[["edit", "v-box_1", "9"]])
    assert out["originals"] == ["Read from the PDF: 1"]
    assert out["actions"] == [["Mark as reviewed", False], ["Undo last correction", False]]
    out = run_app(preview=_batch(), steps=[["edit", "v-box_1", "9"], ["click", "btn-undo"]])
    assert out["fields"]["box_1"]["values"][0]["value"] == "1" and out["originals"] == []
    assert out["messages"]["save-status"] == "Undone: Box 1 Ordinary business income (loss)"


@needs_node
def test_search_and_sort():
    assert _ids(run_app(preview=_batch(), steps=[["search", "yankee char"]])) == ["f3"]
    assert "No K-1 matches" in run_app(preview=_batch(), steps=[["search", "nobody"]])["listHtml"]
    for by, order in (("partner", ["f2", "f1", "f3"]), ("partnership", ["f2", "f3", "f1"]), ("warnings", ["f2", "f3", "f1"])):
        assert _ids(run_app(preview=_batch(), steps=[["sort", by]])) == order


@needs_node
def test_the_keyboard():
    down, up = {"key": "ArrowDown", "altKey": True}, {"key": "ArrowUp", "altKey": True}
    assert _open(run_app(preview=_batch(), steps=[["press", down], ["press", down], ["press", up]])) == ["f2"]
    assert _open(run_app(preview=_batch(), steps=[["sort", "partner"], ["press", down]])) == ["f3"]
    out = run_app(preview=_batch(), steps=[["press", down], ["press", {"code": "KeyW", "altKey": True}]])
    assert "1 of 2" in out["warningNav"]
    out = run_app(preview=_batch(), steps=[["type", "v-box_1", "9"], ["press", {"code": "KeyR", "altKey": True}]])
    assert out["reviewed"] == "1 of 3 reviewed" and out["fields"]["box_1"]["values"][0]["value"] == "9"
    undo = {"key": "z", "ctrlKey": True}
    out = run_app(preview=_batch(), steps=[["edit", "v-box_1", "9"], ["press", undo]])
    assert out["fields"]["box_1"]["values"][0]["value"] == "1"
    # While something is being typed, Ctrl+Z belongs to the browser.
    out = run_app(preview=_batch(), steps=[["edit", "v-box_1", "9"], ["type", "v-box_1", "95"], ["press", undo]])
    assert out["fields"]["box_1"]["values"][0]["value"] == "95"


@needs_node
def test_a_failed_undo_says_so():
    out = run_app(preview=_batch(), steps=[["edit", "v-box_1", "9"], ["click", "btn-undo"]], failing={"/undo": 500})
    assert out["messages"]["review-alert"] == "The correction was not undone."
    assert out["fields"]["box_1"]["values"][0]["value"] == "9"
