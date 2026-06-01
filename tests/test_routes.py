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
