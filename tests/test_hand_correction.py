"""Correcting a flagged value by hand clears its warning and its amber cell."""
import io

import pytest
from openpyxl import load_workbook

from tests.js_app import k1, needs_node, run_app, value
from tests.xl import find, is_amber, table


@pytest.fixture
def client():
    from app import app as flask_app, _sessions
    flask_app.config["TESTING"] = True
    _sessions.pop("test-session", None)
    with flask_app.test_client() as c:
        with c.session_transaction() as sess:
            sess["id"] = "test-session"
        yield c


ITEM_G_WARNING = ("partner_type: Item G (general or limited partner): neither checkbox "
                  "is marked on the PDF. Check the PDF and enter the partner type by hand.")


def _seed(warnings):
    from app import _sessions
    _sessions["test-session"] = {
        "uploads": {}, "status": {}, "corrections": {},
        "results": {"f1": {
            "source_file": "/tmp/x/demo.pdf", "partner_name": "Test Partner Alpha",
            "partner_ein": "000-11-2345", "partnership_name": "Test Partnership Alpha LLC",
            "partnership_ein": "00-1111111", "tax_year": "2025", "vendor": "generic",
            "fields": {
                "partner_type": {"value": "", "confidence": "low", "corrected": False},
                "box_1": {"value": "45,230", "confidence": "not_calibrated", "corrected": False},
            },
            "warnings": list(warnings), "errors": [], "calibrated": False,
        }},
    }


def test_correcting_item_g_clears_its_warning(client):
    _seed([ITEM_G_WARNING, "box_14: found 31,950 with no code letter. Check the PDF "
                           "and add the code by hand."])
    resp = client.post("/edit", json={"file_id": "f1", "field_key": "partner_type",
                                      "value": "General partner or LLC member-manager"})
    assert resp.status_code == 200

    row = client.get("/preview").get_json()[0]
    assert row["fields"]["partner_type"]["corrected"] is True
    assert not any(w.startswith("partner_type:") for w in row["warnings"])
    # Other fields' warnings are untouched.
    assert any(w.startswith("box_14:") for w in row["warnings"])

    wb = load_workbook(io.BytesIO(client.get("/export").data))
    assert [r[2] for r in table(wb["Warnings"])] == ["Box 14: Self-employment earnings (loss)"]


def test_last_warning_cleared_makes_the_k1_clean_in_excel(client):
    _seed([ITEM_G_WARNING])
    client.post("/edit", json={"file_id": "f1", "field_key": "partner_type",
                               "value": "Limited partner or other LLC member"})
    wb = load_workbook(io.BytesIO(client.get("/export").data))
    assert table(wb["Warnings"]) == []
    status = find(wb["K-1s"], "Status")
    assert status.value == "Corrected by hand" and not is_amber(status)


@needs_node
def test_a_corrected_value_is_not_flagged_on_the_review_screen():
    out = run_app(preview=[k1(fields={"partner_type": value("Limited partner", "low", corrected=True)})])
    field = out["fields"]["partner_type"]
    assert not field["flagged"]
    assert field["values"][0]["state"] == ["corrected"]
    assert field["valueNotes"] == ["Corrected by hand"]


def _partner_row(client, label):
    """(value cell, status cell) on the K-1's own tab."""
    ws = load_workbook(io.BytesIO(client.get("/export?layout=tabs").data))["Test Partner Alpha"]
    return find(ws, label), find(ws, label, column=4)


def test_corrected_cell_is_not_amber_on_the_partner_sheet(client):
    _seed([ITEM_G_WARNING])
    assert is_amber(_partner_row(client, "Item G")[0])
    client.post("/edit", json={"file_id": "f1", "field_key": "partner_type",
                               "value": "Limited partner or other LLC member"})
    cell, status = _partner_row(client, "Item G")
    assert status.value == "Corrected by hand"
    assert not is_amber(cell) and not is_amber(status)


def test_only_the_corrected_code_loses_its_amber_on_the_partner_sheet(client):
    from app import _sessions
    _seed([])
    _sessions["test-session"]["results"]["f1"]["fields"]["box_20"] = [
        {"code": "Z", "value": "12,000", "confidence": "low", "corrected": False},
        {"code": "AH", "value": "3,500", "confidence": "low", "corrected": False},
    ]
    client.post("/edit", json={"file_id": "f1", "field_key": "box_20", "code": "Z",
                               "value": "13,000"})
    z, z_status = _partner_row(client, "Box 20 Z")
    ah, ah_status = _partner_row(client, "Box 20 AH")
    assert (z.value, z_status.value, is_amber(z)) == (13000, "Corrected by hand", False)
    assert (ah.value, ah_status.value, is_amber(ah)) == (3500, "Check", True)
