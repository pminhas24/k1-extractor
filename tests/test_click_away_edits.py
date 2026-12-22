"""Clicking into a value on the Review screen and away again is not a correction."""
import pytest

from tests.js_app import k1, needs_node, run_app, value
from tests.test_hand_correction import client, _seed, ITEM_G_WARNING  # noqa: F401 (fixture)

ITEM_G_NOTE = ITEM_G_WARNING.removeprefix("partner_type: ")


def _preview():
    return [k1(notes=[("partner_type", ITEM_G_NOTE)], fields={
        "partner_type": value("", "low"),
        "box_1": value("45,230"),
        "box_20": [value("12,000", code="Z"), value("3,500", "low", code="AH")],
    })]


def _edit(input_id, text, **kw):
    out = run_app(preview=_preview(), steps=[["edit", input_id, text]], **kw)
    cell = next(v for f in out["fields"].values() for v in f["values"] if v["id"] == input_id)
    return out, cell


@needs_node
@pytest.mark.parametrize("input_id", ["v-partner_type", "v-box_1", "v-box_20-0", "v-box_20-1"])
def test_clicking_away_without_typing_saves_nothing(input_id):
    out, cell = _edit(input_id, None)
    assert out["posts"] == []
    assert "saved" not in cell["state"]
    assert out["fields"]["partner_type"]["notes"] == [ITEM_G_NOTE]


@needs_node
@pytest.mark.parametrize("text", ["—", " — ", "", "  "])
def test_a_blank_value_left_blank_saves_nothing(text):
    out, cell = _edit("v-partner_type", text)
    assert out["posts"] == []
    assert cell["value"] == ""
    assert out["fields"]["partner_type"]["flagged"]


@needs_node
def test_a_dash_typed_over_a_value_is_not_saved():
    out, cell = _edit("v-box_1", "—")
    assert out["posts"] == []
    assert cell["value"] == "45,230"


@needs_node
def test_a_dash_typed_as_a_code_value_is_not_saved():
    out, cell = _edit("v-box_20-0", "—")
    assert out["posts"] == []
    assert cell["value"] == "12,000"


@needs_node
def test_a_real_change_is_still_saved():
    out, cell = _edit("v-box_1", "46,000")
    assert out["posts"] == [{"file_id": "f1", "field_key": "box_1", "value": "46,000"}]
    assert cell["value"] == "46,000"
    assert cell["state"] == ["saved", "corrected"]


@needs_node
def test_only_the_code_that_changed_is_sent():
    """The untouched AH code is still low confidence and must stay flagged."""
    out, _ = _edit("v-box_20-0", "13,000")
    assert out["posts"] == [{"file_id": "f1", "field_key": "box_20", "code": "Z", "value": "13,000"}]
    z, ah = out["fields"]["box_20"]["values"]
    assert "corrected" in z["state"] and ah["state"] == ["check"]


def test_server_refuses_the_dash_placeholder_and_keeps_the_warning(client):  # noqa: F811
    _seed([ITEM_G_WARNING])
    resp = client.post("/edit", json={"file_id": "f1", "field_key": "partner_type", "value": "—"})
    assert resp.status_code == 400
    row = client.get("/preview").get_json()[0]
    assert row["fields"]["partner_type"] == {"value": "", "confidence": "low", "corrected": False}
    assert row["warnings"] == [ITEM_G_WARNING]
