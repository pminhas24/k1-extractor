"""Correcting a flagged value by hand clears its warning and its amber cell."""
import io

import pytest
from openpyxl import load_workbook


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


def test_preview_cell_for_a_corrected_value_is_not_amber():
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "static", "js", "app.js"), encoding="utf-8") as f:
        js = f.read()
    assert "fv.corrected" in js
    assert "corrected: 'Corrected by hand'" in js
