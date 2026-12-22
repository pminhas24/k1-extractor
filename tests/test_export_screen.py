"""The Export screen: layouts, which fields show, the counts and what is remembered."""
from extractor.field_map import FIELD_MAP
from tests.js_app import k1, needs_node, run_app, value

COUNTS = {"shown": 18, "hidden": 24, "kept": ["Box 14 Self-employment earnings (loss)"],
          "left_out": ["Item E Partner's SSN or TIN"]}
PREVIEW = [k1(fields={"box_1": value("5"), "box_2": value(""), "box_20": [value("7", code="Z")]})]


def _export(*steps, **kw):
    return run_app(preview=PREVIEW, steps=[["click", "btn-to-export"], *steps], counts=COUNTS, **kw)


@needs_node
def test_defaults_and_counts():
    out = _export()
    assert out["chosen"] == ["layout-sheet", "show-filled"]
    assert out["download"] == ["Download Excel", "/export?layout=sheet&show=filled"]
    assert out["exportCounts"] == ["18 fields visible, 24 hidden", (
        "Still visible because of a warning: Box 14 Self-employment earnings (loss). "
        "Left out of the file completely: Item E Partner's SSN or TIN.")]
    assert not out["pickerOpen"]


@needs_node
def test_choosing_a_layout_changes_the_download():
    out = _export(["pick", "layout-files"], ["pick", "show-all"])
    assert out["download"] == ["Download zip", "/export?layout=files&show=all"]


@needs_node
def test_let_me_choose_starts_from_the_filled_fields_and_both_id_numbers():
    out = _export(["pick", "show-choose"])
    assert out["pickerOpen"]
    assert out["picked"] == ["partnership_ein", "tax_year", "partner_ein", "box_1", "box_20"]
    assert out["download"][1] == "/export?layout=sheet&show=choose&fields=partnership_ein,tax_year,partner_ein,box_1,box_20"


@needs_node
def test_select_all_clear_and_single_ticks():
    assert set(_export(["pick", "show-choose"], ["click", "btn-select-all"])["picked"]) == {*FIELD_MAP, "tax_year"}
    out = _export(["pick", "show-choose"], ["click", "btn-clear-fields"], ["pick", "pick-box_5"])
    assert out["download"][1].endswith("&fields=box_5")


@needs_node
def test_choices_are_remembered_until_starting_over():
    chosen = [["pick", "layout-tabs"], ["pick", "show-choose"], ["pick", "pick-box_1"]]
    out = _export(*chosen, ["click", "btn-back"], ["click", "btn-review-back"], ["choose", [{"name": "new.pdf"}]],
                  ["click", "btn-process"], ["click", "btn-to-export"])
    assert out["uploads"] == 2
    assert out["chosen"] == ["layout-tabs", "show-choose"]
    assert "box_1" not in out["picked"] and "box_20" in out["picked"]
    out = _export(*chosen, ["click", "btn-start-over"], ["start"], ["click", "btn-to-export"])
    assert out["chosen"] == ["layout-sheet", "show-filled"]
    assert "box_1" in out["picked"]


@needs_node
def test_id_numbers_say_they_are_left_out_completely():
    from app import app as flask_app
    html = flask_app.test_client().get("/").get_data(as_text=True)
    for key in ("partner_ein", "partnership_ein"):
        label = html[html.index(f'id="pick-{key}"'):].split("</label>")[0]
        assert "left out of the file completely" in label
    assert html.count("left out of the file completely") == 2
