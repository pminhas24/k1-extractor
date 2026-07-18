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
