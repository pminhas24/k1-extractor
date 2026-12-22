"""Correcting a flagged value by hand clears its warning and its amber cell."""
import io

import pytest
from openpyxl import load_workbook

from tests.js_app import k1, needs_node, run_app, value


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
    issues = [r[1] for r in wb["Warnings"].iter_rows(min_row=2, values_only=True)]
    assert not any(str(i).startswith("partner_type:") for i in issues)


def test_last_warning_cleared_makes_the_row_clean_in_excel(client):
    _seed([ITEM_G_WARNING])
    client.post("/edit", json={"file_id": "f1", "field_key": "partner_type",
                               "value": "Limited partner or other LLC member"})
    wb = load_workbook(io.BytesIO(client.get("/export").data))
    assert [r for r in wb["Warnings"].iter_rows(min_row=2, values_only=True)] == []
    # Analysis row fill: green (clean), not amber.
    assert wb["Analysis"]["A2"].fill.fgColor.rgb.endswith("C6EFCE")


@needs_node
def test_a_corrected_value_is_not_flagged_on_the_review_screen():
    out = run_app(preview=[k1(fields={"partner_type": value("Limited partner", "low", corrected=True)})])
    field = out["fields"]["partner_type"]
    assert not field["flagged"]
    assert field["values"][0]["state"] == ["corrected"]
    assert field["valueNotes"] == ["Corrected by hand"]


def _partner_row(client, label):
    wb = load_workbook(io.BytesIO(client.get("/export").data))
    return next(row for row in wb["Test Partner Alpha"].iter_rows(min_row=2)
                if str(row[0].value).strip() == label)


def _is_amber(cell):
    return cell.fill.fgColor.rgb.endswith("FFD966")


def test_corrected_cell_is_not_amber_on_the_partner_sheet(client):
    _seed([ITEM_G_WARNING])
    assert _is_amber(_partner_row(client, "Partner Type")[1])
    client.post("/edit", json={"file_id": "f1", "field_key": "partner_type",
                               "value": "Limited partner or other LLC member"})
    row = _partner_row(client, "Partner Type")
    assert row[2].value == "Corrected by hand"
    assert not _is_amber(row[1])


def test_only_the_corrected_code_loses_its_amber_on_the_partner_sheet(client):
    from app import _sessions
    _seed([])
    _sessions["test-session"]["results"]["f1"]["fields"]["box_20"] = [
        {"code": "Z", "value": "12,000", "confidence": "low", "corrected": False},
        {"code": "AH", "value": "3,500", "confidence": "low", "corrected": False},
    ]
    client.post("/edit", json={"file_id": "f1", "field_key": "box_20", "code": "Z",
                               "value": "13,000"})
    z = _partner_row(client, "Box 20: Other Information Code Z")
    ah = _partner_row(client, "Box 20: Other Information Code AH")
    assert (z[1].value, z[2].value, _is_amber(z[1])) == (13000, "Corrected by hand", False)
    assert (ah[1].value, ah[2].value, _is_amber(ah[1])) == (3500, "Low (check)", True)
