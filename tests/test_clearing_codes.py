"""Clearing or editing one letter code: the screen, the server and the export agree."""
import io

import pytest
from openpyxl import load_workbook

import app as app_module
from tests.js_app import k1, needs_node, run_app, value

ORPHAN = "box_20: found 5,000 with no code letter. Check the PDF and add the code by hand."


@pytest.fixture
def client():
    fields = {"box_1": {"value": "10", "confidence": "high", "corrected": False},
              "box_20": [{"code": c, "value": v, "confidence": "high", "corrected": False}
                         for c, v in (("Z", "12,000"), ("AH", "3,500"))]}
    app_module._sessions["codes"] = {"uploads": {}, "status": {}, "corrections": {}, "results": {"f": {
        "source_file": "a.pdf", "partner_name": "Test Partner Alpha", "partner_ein": "", "partnership_name": "",
        "partnership_ein": "", "tax_year": "2025", "vendor": "generic", "errors": [], "warnings": [ORPHAN],
        "fields": fields}}}
    with app_module.app.test_client() as c:
        with c.session_transaction() as sess:
            sess["id"] = "codes"
        yield c


def edit(client, code, text):
    return client.post("/edit", json={"file_id": "f", "field_key": "box_20", "code": code, "value": text}).status_code


def codes(client):
    return [(c["code"], c["value"], c["corrected"]) for c in client.get("/preview").get_json()[0]["fields"]["box_20"]]


def box_20_notes(client):
    return [n["message"] for n in client.get("/preview").get_json()[0]["notes"] if n["field"] == "box_20"]


def test_clearing_a_code_is_saved_and_exported(client):
    assert edit(client, "Z", "") == 200
    assert codes(client) == [("Z", "", True), ("AH", "3,500", False)]
    ws = load_workbook(io.BytesIO(client.get("/export?layout=tabs").data))["Test Partner Alpha"]
    rows = {r[0]: r[2:4] for r in ws.iter_rows(values_only=True)}
    assert rows["Box 20 Z"] == ("—", "Corrected by hand")
    assert rows["Box 20 AH"] == (3500, "Read from PDF")


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_new_code_without_an_amount_is_refused(client, blank):
    assert edit(client, "Q", blank) == 400
    assert [c[0] for c in codes(client)] == ["Z", "AH"]
    assert box_20_notes(client)


@pytest.mark.parametrize("text", ["", "12,500"])
def test_changing_one_code_keeps_the_warning_about_another_amount(client, text):
    edit(client, "Z", text)
    assert "5,000" in box_20_notes(client)[0]


def test_adding_the_missing_code_clears_that_warning(client):
    assert edit(client, "A", "5,000") == 200
    assert box_20_notes(client) == []


@needs_node
def test_a_cleared_code_is_green_only_when_the_server_saved_it():
    fields = {"box_20": [value("12,000", code="Z")]}
    saved = run_app([k1(fields=fields)], [["edit", "v-box_20-0", ""]])["fields"]["box_20"]["values"][0]
    assert saved["value"] == "" and "corrected" in saved["state"]
    refused = run_app([k1(fields=fields)], [["edit", "v-box_20-0", ""]],
                      failing={"/edit": 400})["fields"]["box_20"]["values"][0]
    assert refused["value"] == "12,000" and refused["state"] == ["rejected"]
