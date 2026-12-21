"""Clicking into a preview cell and away again must not count as a correction."""
import pytest

from tests.js_app import needs_node, run_app
from tests.test_hand_correction import client, _seed, ITEM_G_WARNING  # noqa: F401 (fixture)

OPTIONS = [{"key": k, "label": k} for k in ("partner_type", "box_1", "box_20")]


def _preview():
    return [{
        "file_id": "f1", "partner_name": "Test Partner Alpha", "warnings": [ITEM_G_WARNING],
        "fields": {
            "partner_type": {"value": "", "confidence": "low", "corrected": False},
            "box_1": {"value": "45,230", "confidence": "high", "corrected": False},
            "box_20": [
                {"code": "Z", "value": "12,000", "confidence": "high", "corrected": False},
                {"code": "AH", "value": "3,500", "confidence": "low", "corrected": False},
            ],
        },
    }]


def _edit(key, text, **kw):
    out = run_app(preview=_preview(), options=OPTIONS, edits=[{"key": key, "text": text}], **kw)
    cell = next(c for c in out["cells"] if c["key"] == key)
    return out["posts"], cell


@needs_node
@pytest.mark.parametrize("key", ["partner_type", "box_1", "box_20"])
def test_clicking_away_without_typing_saves_nothing(key):
    posts, cell = _edit(key, None)
    assert posts == []
    assert cell["style"] == {}      # not painted as saved


@needs_node
@pytest.mark.parametrize("text", ["—", " — ", ""])
def test_a_blank_cell_left_blank_saves_nothing(text):
    posts, cell = _edit("partner_type", text)
    assert posts == []
    assert cell["text"] == "—"      # the placeholder is put back


@needs_node
def test_a_dash_typed_over_a_value_is_not_saved():
    posts, cell = _edit("box_1", "—")
    assert posts == []
    assert cell["text"] == "45,230"


@needs_node
def test_a_dash_typed_as_a_code_value_is_not_saved():
    posts, cell = _edit("box_20", "Z=—; AH=3,500")
    assert posts == []
    assert cell["text"] == "Z=12,000; AH=3,500"


@needs_node
def test_a_real_change_is_still_saved():
    posts, cell = _edit("box_1", "46,000")
    assert posts == [{"file_id": "f1", "field_key": "box_1", "value": "46,000"}]
    assert cell["style"] == {"background": "#d1fae5"}


@needs_node
def test_only_the_code_that_changed_is_sent():
    """The untouched AH code is still low confidence and must stay flagged."""
    posts, _ = _edit("box_20", "Z=13,000; AH=3,500")
    assert posts == [{"file_id": "f1", "field_key": "box_20", "code": "Z", "value": "13,000"}]


def test_server_refuses_the_dash_placeholder_and_keeps_the_warning(client):  # noqa: F811
    _seed([ITEM_G_WARNING])
    resp = client.post("/edit", json={"file_id": "f1", "field_key": "partner_type", "value": "—"})
    assert resp.status_code == 400
    row = client.get("/preview").get_json()[0]
    assert row["fields"]["partner_type"] == {"value": "", "confidence": "low", "corrected": False}
    assert row["warnings"] == [ITEM_G_WARNING]
