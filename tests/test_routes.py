import io
import json
import pytest
from app import app as flask_app


@pytest.fixture
def client():
    flask_app.config["TESTING"] = True
    from app import _sessions
    _sessions.pop("test-session", None)  # clear any state from previous test
    with flask_app.test_client() as client:
        with client.session_transaction() as sess:
            sess["id"] = "test-session"
        yield client


def test_index_returns_200(client):
    resp = client.get("/")
    assert resp.status_code == 200


def test_upload_accepts_pdf(client):
    data = {"files": (io.BytesIO(b"%PDF-1.4 fake"), "test.pdf")}
    resp = client.post("/upload", data=data, content_type="multipart/form-data")
    assert resp.status_code == 200
    body = json.loads(resp.data)
    assert "file_ids" in body
    assert len(body["file_ids"]) == 1


def test_status_returns_dict(client):
    resp = client.get("/status")
    assert resp.status_code == 200
    body = json.loads(resp.data)
    assert isinstance(body, dict)


def test_preview_returns_empty_before_extraction(client):
    resp = client.get("/preview")
    assert resp.status_code == 200
    body = json.loads(resp.data)
    assert body == []


def test_edit_updates_field(client):
    # Set up a fake result in the session store.
    from app import _sessions
    _sessions["test-session"] = {
        "uploads": {},
        "results": {
            "file1": {
                "fields": {"box_1": {"value": "45,230", "confidence": "high", "corrected": False}}
            }
        },
        "corrections": {},
        "status": {},
    }
    payload = {"file_id": "file1", "field_key": "box_1", "value": "46,000"}
    resp = client.post("/edit", json=payload)
    assert resp.status_code == 200
    updated = _sessions["test-session"]["results"]["file1"]["fields"]["box_1"]
    assert updated["value"] == "46,000"
    assert updated["corrected"] is True


def test_export_returns_xlsx(client):
    from app import _sessions
    _sessions["test-session"] = {
        "uploads": {},
        "results": {},
        "corrections": {},
        "status": {},
    }
    resp = client.get("/export")
    assert resp.status_code == 200
    assert "spreadsheetml" in resp.content_type or "octet-stream" in resp.content_type


def _make_result(name, ein, box1, source_path):
    """Full serialized result dict as /extract would store it."""
    return {
        "source_file": source_path,
        "partner_name": name,
        "partner_ein": ein,
        "partnership_name": "Test Partnership LLC",
        "partnership_ein": "00-7654321",
        "tax_year": "2024",
        "vendor": "generic",
        "fields": {
            "box_1": {"value": box1, "confidence": "high", "corrected": False},
        },
        "warnings": [],
        "errors": [],
    }


def _seed_box20_result():
    """Seed the test session with one result carrying box_20 = [Z=12,000, AH=3,500]."""
    from app import _sessions

    result = _make_result("Zulu Partner", "00-0000009", "45,230", "/tmp/fake/k1.pdf")
    result["fields"]["box_20"] = [
        {"code": "Z", "value": "12,000", "confidence": "high", "corrected": False},
        {"code": "AH", "value": "3,500", "confidence": "high", "corrected": False},
    ]
    _sessions["test-session"] = {
        "uploads": {},
        "results": {"f1": result},
        "corrections": {},
        "status": {"f1": "done"},
    }
    return result


def test_edit_box20_without_code_returns_error(client):
    """GOAL item (b) regression: a code-less edit to a list field must be an explicit
    4xx, not {"ok": true} — the old code silently no-opped and the UI showed the cell
    as saved while the server kept the old values."""
    _seed_box20_result()

    resp = client.post(
        "/edit", json={"file_id": "f1", "field_key": "box_20", "value": "Z=99,999"}
    )
    assert 400 <= resp.status_code < 500, "code-less edit to a list field must be rejected"
    assert json.loads(resp.data).get("ok") is not True

    # Server state must be untouched.
    preview = json.loads(client.get("/preview").data)
    box20 = preview[0]["fields"]["box_20"]
    assert [(mc["code"], mc["value"]) for mc in box20] == [("Z", "12,000"), ("AH", "3,500")]
    assert all(mc["corrected"] is False for mc in box20)


def test_edit_box20_code_updates_only_that_code(client):
    """GOAL item (b): editing code Z updates Z only; AH untouched; Excel reflects it."""
    _seed_box20_result()

    resp = client.post(
        "/edit",
        json={"file_id": "f1", "field_key": "box_20", "code": "Z", "value": "15,000"},
    )
    assert resp.status_code == 200

    preview = json.loads(client.get("/preview").data)
    box20 = {mc["code"]: mc for mc in preview[0]["fields"]["box_20"]}
    assert box20["Z"]["value"] == "15,000"
    assert box20["Z"]["corrected"] is True
    assert box20["AH"]["value"] == "3,500"
    assert box20["AH"]["corrected"] is False
    assert preview[0]["fields"]["box_1"]["value"] == "45,230"

    from openpyxl import load_workbook

    resp = client.get("/export")
    wb = load_workbook(io.BytesIO(resp.data))
    ws = wb["Analysis"]
    headers = [c.value for c in ws[1]]
    box20_col = headers.index("Box 20: Other Information")
    row = next(ws.iter_rows(min_row=2, values_only=True))
    assert row[box20_col] == "Z=15,000; AH=3,500"


def test_edit_box20_unknown_code_is_added_not_silently_dropped(client):
    """GOAL item (b): an edit naming a code not yet in the list must never be a silent
    no-op — this server supports it by appending the new code as corrected."""
    _seed_box20_result()

    resp = client.post(
        "/edit",
        json={"file_id": "f1", "field_key": "box_20", "code": "V", "value": "500"},
    )
    assert resp.status_code == 200

    preview = json.loads(client.get("/preview").data)
    box20 = {mc["code"]: mc for mc in preview[0]["fields"]["box_20"]}
    assert "V" in box20, "new code must be appended, not silently dropped"
    assert box20["V"]["value"] == "500"
    assert box20["V"]["corrected"] is True
    assert box20["Z"]["value"] == "12,000"
    assert box20["AH"]["value"] == "3,500"


def test_edit_unknown_file_or_field_returns_404(client):
    """GOAL item (b): the server must never answer {"ok": true} for an edit it did not
    apply — unknown file_id or field_key is an explicit 404."""
    _seed_box20_result()

    resp = client.post(
        "/edit", json={"file_id": "nope", "field_key": "box_1", "value": "1"}
    )
    assert resp.status_code == 404

    resp = client.post(
        "/edit", json={"file_id": "f1", "field_key": "box_99", "value": "1"}
    )
    assert resp.status_code == 404


def test_edit_targets_correct_file_when_order_scrambled(client):
    """GOAL item (a): /preview must expose each result's file_id, and an edit must
    land on the intended file even when results insertion order differs from upload
    order. The old frontend matched on source_file (a temp path, never equal to the
    upload name) and silently fell back to array-index alignment."""
    from app import _sessions

    # Pre-seed the session store so _get_session() keeps our session id.
    _sessions["test-session"] = {"uploads": {}, "results": {}, "corrections": {}, "status": {}}

    files = [
        ("alpha.pdf", "Alpha Partner", "00-0000001", "11,111"),
        ("bravo.pdf", "Bravo Partner", "00-0000002", "22,222"),
        ("charlie.pdf", "Charlie Partner", "00-0000003", "33,333"),
    ]
    data = {"files": [(io.BytesIO(b"%PDF-1.4 fake"), fname) for fname, *_ in files]}
    resp = client.post("/upload", data=data, content_type="multipart/form-data")
    file_ids = json.loads(resp.data)["file_ids"]
    assert len(file_ids) == 3

    session_data = _sessions["test-session"]
    # Insert results in an order DIFFERENT from upload order: charlie, alpha, bravo.
    for idx in (2, 0, 1):
        fname, name, ein, box1 = files[idx]
        # Mimic real extraction: source_file is the full temp path, not the upload name.
        source_path = session_data["uploads"][file_ids[idx]]["path"]
        session_data["results"][file_ids[idx]] = _make_result(name, ein, box1, source_path)
        session_data["status"][file_ids[idx]] = "done"

    # /preview must say which file_id each result belongs to.
    preview = json.loads(client.get("/preview").data)
    assert len(preview) == 3
    assert all("file_id" in r for r in preview), "/preview results must carry file_id"
    by_fid = {r["file_id"]: r for r in preview}
    assert by_fid[file_ids[1]]["partner_name"] == "Bravo Partner"

    # Edit the MIDDLE upload (bravo) by its file_id.
    resp = client.post(
        "/edit", json={"file_id": file_ids[1], "field_key": "box_1", "value": "99,999"}
    )
    assert resp.status_code == 200

    by_fid = {r["file_id"]: r for r in json.loads(client.get("/preview").data)}
    assert by_fid[file_ids[1]]["fields"]["box_1"]["value"] == "99,999"
    assert by_fid[file_ids[1]]["fields"]["box_1"]["corrected"] is True
    assert by_fid[file_ids[0]]["fields"]["box_1"]["value"] == "11,111"
    assert by_fid[file_ids[2]]["fields"]["box_1"]["value"] == "33,333"

    # Exported Excel must reflect the correction on exactly the right partner.
    from openpyxl import load_workbook

    resp = client.get("/export")
    wb = load_workbook(io.BytesIO(resp.data))
    ws = wb["Analysis"]
    headers = [c.value for c in ws[1]]
    name_col = headers.index("Partner Name")
    box1_col = headers.index("Box 1: Ordinary Business Income (Loss)")
    rows = {row[name_col]: row[box1_col] for row in ws.iter_rows(min_row=2, values_only=True)}
    assert rows["Bravo Partner"] == "99,999"
    assert rows["Alpha Partner"] == "11,111"
    assert rows["Charlie Partner"] == "33,333"
