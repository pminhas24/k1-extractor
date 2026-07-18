"""GOAL item (c): a combined PDF must yield one result per partner, not just groups[0]."""
import io
import json
import os
import time

import pytest

from app import app as flask_app

FIXTURE = os.path.join(os.path.dirname(__file__), "pdfs", "multi_partner.pdf")

EXPECTED = [
    ("Test Partner Alpha", "000-11-2345", "11,111"),
    ("Test Partner Bravo", "000-22-3456", "22,222"),
    ("Test Partner Charlie", "000-33-4567", "33,333"),
]


@pytest.fixture
def client():
    flask_app.config["TESTING"] = True
    from app import _sessions
    _sessions.pop("test-session", None)
    with flask_app.test_client() as client:
        with client.session_transaction() as sess:
            sess["id"] = "test-session"
        yield client


def test_extract_all_k1s_returns_one_result_per_partner():
    from extractor.orchestrator import extract_all_k1s

    results = extract_all_k1s(FIXTURE)
    assert len(results) == 3

    for result, (name, ssn, box1) in zip(results, EXPECTED):
        assert result.errors == []
        assert result.partner_name == name
        assert result.partner_ein == ssn
        assert result.fields["box_1"].value == box1
        assert result.partnership_name == "Test Partnership Alpha LLC"
        assert result.partnership_ein == "00-1111111"
        assert result.tax_year == "2024"
        assert result.vendor == "generic"

    # No cross-partner page bleed: each result used exactly its own page.
    assert [r.pages_used for r in results] == [[0], [1], [2]]


def test_extract_k1_still_returns_first_partner_never_raises():
    """extract_k1's original contract is preserved: single result, never raises."""
    from extractor.orchestrator import extract_k1

    result = extract_k1(FIXTURE)
    assert result.partner_name == "Test Partner Alpha"

    bad = extract_k1(os.path.join(os.path.dirname(__file__), "pdfs", "does_not_exist.pdf"))
    assert bad.errors


def test_app_serves_and_exports_all_partners(client):
    """Adversarial route test: upload the 3-partner fixture and require /preview and
    the exported Excel to carry all three partners. Fails against the old code, which
    stored only groups[0]."""
    with open(FIXTURE, "rb") as f:
        data = {"files": (io.BytesIO(f.read()), "multi_partner.pdf")}
    resp = client.post("/upload", data=data, content_type="multipart/form-data")
    file_ids = json.loads(resp.data)["file_ids"]
    assert len(file_ids) == 1

    resp = client.post("/extract", json={"file_ids": file_ids})
    assert resp.status_code == 200

    deadline = time.time() + 15
    while time.time() < deadline:
        statuses = json.loads(client.get("/status").data)
        if statuses and all(s not in ("pending", "extracting") for s in statuses.values()):
            break
        time.sleep(0.05)
    else:
        pytest.fail("extraction did not finish in time")

    assert statuses[file_ids[0]] == "done"

    preview = json.loads(client.get("/preview").data)
    assert len(preview) == 3, f"expected one preview row per partner, got {len(preview)}"
    by_name = {r["partner_name"]: r for r in preview}
    for name, ssn, box1 in EXPECTED:
        assert name in by_name
        assert by_name[name]["partner_ein"] == ssn
        assert by_name[name]["fields"]["box_1"]["value"] == box1
        assert "file_id" in by_name[name]

    # Every result is editable by its file_id (distinct keys per partner).
    assert len({r["file_id"] for r in preview}) == 3
    bravo_fid = by_name["Test Partner Bravo"]["file_id"]
    resp = client.post(
        "/edit", json={"file_id": bravo_fid, "field_key": "box_1", "value": "99,999"}
    )
    assert resp.status_code == 200

    from openpyxl import load_workbook

    resp = client.get("/export")
    wb = load_workbook(io.BytesIO(resp.data))
    ws = wb["Analysis"]
    headers = [c.value for c in ws[1]]
    name_col = headers.index("Partner Name")
    box1_col = headers.index("Box 1: Ordinary Business Income (Loss)")
    rows = {row[name_col]: row[box1_col] for row in ws.iter_rows(min_row=2, values_only=True)}
    assert rows == {
        "Test Partner Alpha": "11,111",
        "Test Partner Bravo": "99,999",
        "Test Partner Charlie": "33,333",
    }
