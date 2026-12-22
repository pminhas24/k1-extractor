"""Form names, groups and plain-English warnings, and the routes that serve them."""
import re

import pytest

from extractor.field_map import FIELD_MAP
from form_labels import GROUPS, field_options, form_item, problem_text, review_notes
from tests.test_hand_correction import client, _seed, ITEM_G_WARNING  # noqa: F401 (fixture)


def test_every_field_is_in_exactly_one_group():
    keys = [key for _, _, group in GROUPS for key in group]
    assert sorted(keys) == sorted([*FIELD_MAP, "tax_year"])
    assert [o["key"] for o in field_options()] == keys


def test_form_items():
    assert [form_item(k) for k in ("box_14", "box_9a", "partner_type", "capital_ending", "liability_recourse",
                                   "tax_year")] == ["Box 14", "Box 9a", "Item G", "Item L", "Item K1", ""]


@pytest.mark.parametrize("warning, field, group, start", [
    ("low_confidence: box_9a", "box_9a", None, "This was not in its usual place"),
    ("not_found: partner_ein (expected on every K-1)", "partner_ein", None, "Not found on the PDF"),
    ("box_14: found 31,950 with no code letter.", "box_14", None, "Found 31,950 with no code"),
    (ITEM_G_WARNING, "partner_type", None, "Item G (general or limited partner)"),
    ("capital_account: beginning + contributions comes to 5", None, "capital", "Beginning + contributions"),
    ("form_fields: this PDF has a form", None, None, "This PDF has a form"),
    ("something new", None, None, "Something new"),
])
def test_warnings_become_plain_english_beside_their_field(warning, field, group, start):
    (note,) = review_notes({"warnings": [warning], "fields": {}})
    assert (note["field"], note["group"]) == (field, group)
    assert note["message"].startswith(start)
    assert not re.search(r"[a-z]_[a-z0-9]", note["message"])


def test_repeated_warnings_are_listed_once():
    assert len(review_notes({"warnings": ["low_confidence: box_20"] * 3, "fields": {}})) == 1


def test_a_low_value_without_its_own_warning_still_gets_one():
    low = {"value": "1", "confidence": "low", "corrected": False}
    fields = {"box_1": low, "box_2": {**low, "corrected": True}, "box_20": [{**low, "code": "Z"}]}
    assert [n["field"] for n in review_notes({"warnings": [], "fields": fields})] == ["box_1", "box_20"]


def test_a_pdf_with_nothing_readable_says_so():
    blank = {"value": "", "confidence": "not_found", "corrected": False}
    notes = review_notes({"warnings": [], "fields": {"box_1": blank, "box_20": []}})
    assert [n["field"] for n in notes] == [None]
    assert notes[0]["message"].startswith("Nothing could be read from this PDF.")
    zero = review_notes({"warnings": [], "fields": {"box_1": {**blank, "value": "0"}}})
    assert zero == []


def test_errors_never_show_paths_or_code():
    assert problem_text("No K-1 pages found in PDF").startswith("No K-1 was found in this PDF.")
    assert "Temp" not in problem_text(r"[Errno 2] C:\Users\x\Temp\a.pdf")


def test_preview_carries_notes_and_problems(client):  # noqa: F811
    from app import _sessions
    _seed([ITEM_G_WARNING])
    _sessions["test-session"]["results"]["f1"]["errors"] = ["No K-1 pages found in PDF"]
    row = client.get("/preview").get_json()[0]
    assert [n["field"] for n in row["notes"]] == ["partner_type"]
    assert row["problems"] == [problem_text("No K-1 pages found in PDF")]


# --------------------------------------------------------------------- /edit

def test_correcting_a_name_also_changes_the_heading_and_the_export(client):  # noqa: F811
    from app import _sessions
    _seed([])
    _sessions["test-session"]["results"]["f1"]["fields"]["partner_name"] = {
        "value": "Test Partner Alpha", "confidence": "high", "corrected": False}
    client.post("/edit", json={"file_id": "f1", "field_key": "partner_name", "value": "Test Partner Beta"})
    row = client.get("/preview").get_json()[0]
    assert row["partner_name"] == row["fields"]["partner_name"]["value"] == "Test Partner Beta"


def _edit_box_20(client, box_20, **edit):  # noqa: F811
    from app import _sessions
    _seed([])
    _sessions["test-session"]["results"]["f1"]["fields"]["box_20"] = box_20
    resp = client.post("/edit", json={"file_id": "f1", "field_key": "box_20", "value": "5", **edit})
    return resp.status_code, client.get("/preview").get_json()[0]["fields"]["box_20"]


def _z(value):
    return {"code": "Z", "value": value, "confidence": "high", "corrected": False}


def test_the_second_of_two_equal_codes_can_be_edited(client):  # noqa: F811
    status, codes = _edit_box_20(client, [_z("1"), _z("2")], code="Z", occurrence=1)
    assert status == 200
    assert [(c["value"], c["corrected"]) for c in codes] == [("1", False), ("5", True)]


@pytest.mark.parametrize("occurrence", [2, -1, "1"])
def test_an_unknown_occurrence_is_refused(client, occurrence):  # noqa: F811
    status, codes = _edit_box_20(client, [_z("1"), _z("2")], code="Z", occurrence=occurrence)
    assert (status, codes) == (404, [_z("1"), _z("2")])


def test_a_code_can_be_added_when_the_box_was_not_found(client):  # noqa: F811
    status, codes = _edit_box_20(client, {"value": "", "confidence": "not_found", "corrected": False}, code="Z")
    assert status == 200
    assert [(c["code"], c["value"], c["corrected"]) for c in codes] == [("Z", "5", True)]
