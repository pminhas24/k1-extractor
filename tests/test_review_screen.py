"""The Review screen: the list of K-1s, the grouped fields, warnings and saving."""
import re

import pytest

from extractor.field_map import FIELD_MAP
from tests.js_app import k1, needs_node, run_app, value

CODE_NAME = re.compile(r"\b(?:box_\w+|capital_\w+|liability_\w+|partner_\w+|partnership_\w+|"
                       r"entity_type|low_confidence|not_found|not_calibrated|form_fields)\b")


def _all_fields():
    fields = {key: [] if d.get("multi_code") else value("", "not_found") for key, d in FIELD_MAP.items()}
    fields.update(partner_name=value("Test Partner Alpha"), box_1=value("45,230"),
                  box_14=[value("31,950", code="A")], capital_ending=value("0"))
    return fields


@needs_node
def test_fields_are_grouped_and_empty_boxes_hidden_at_first():
    out = run_app(preview=[k1(fields=_all_fields(), notes=[("partner_type", "Check Item G.")])])
    assert out["groups"] == ["Partnership", "Partner", "Income", "Deductions and other",
                             "Share of profit, loss and capital", "Capital account", "Liabilities",
                             "Built-in gain or loss"]
    # Filled (a printed 0 counts), flagged, and the tax year.
    assert set(out["fields"]) == {"tax_year", "partner_name", "partner_type", "box_1", "box_14", "capital_ending"}


@needs_node
def test_show_empty_boxes_shows_every_field():
    out = run_app(preview=[k1(fields=_all_fields())], steps=[["check", "show-empty", True]])
    assert set(out["fields"]) == set(FIELD_MAP) | {"tax_year"}


@needs_node
def test_only_form_names_are_shown():
    out = run_app(preview=[k1(fields=_all_fields())], steps=[["check", "show-empty", True]])
    assert out["fields"]["box_14"]["label"] == "Box 14 Self-employment earnings (loss)"
    assert out["fields"]["partner_type"]["label"] == "Item G General or limited partner"
    assert not CODE_NAME.search(out["detailText"])
    assert not CODE_NAME.search(" ".join(re.findall(r'aria-label="([^"]*)"', out["detailHtml"])))


@needs_node
def test_each_warning_sits_beside_its_own_field():
    out = run_app(preview=[k1(fields=_all_fields(), notes=[
        ("box_1", "Check Box 1."), (None, "capital", "The totals differ."), (None, "Typed values may be missing.")])])
    assert out["fields"]["box_1"]["notes"] == ["Check Box 1."]
    assert [key for key, f in out["fields"].items() if f["flagged"]] == ["box_1"]
    for text in ("The totals differ.", "Typed values may be missing."):
        assert out["detailText"].count(text) == 1
    assert out["detailText"].index("Capital account") < out["detailText"].index("The totals differ.")
    assert "3 warnings" in out["list"][0]["text"]


def _batch(n, flagged=()):
    return [k1(f"f{i}", partner_name=f"Test Partner {i}", fields={"box_1": value(str(i))},
               notes=[("box_1", "Check it.")] if i in flagged else []) for i in range(1, n + 1)]


@needs_node
@pytest.mark.parametrize("n", [1, 5, 100])
def test_the_list_shows_every_k1(n):
    out = run_app(preview=_batch(n, flagged={1}))
    assert len(out["list"]) == n
    assert out["list"][0]["text"] == "Test Partner 1 Test Partnership Alpha LLC Needs review 1 warning"
    assert out["filters"] == [f"All ({n})", "Needs review (1)"]
    assert [row["current"] for row in out["list"]] == [True] + [False] * (n - 1)


@needs_node
def test_choosing_a_k1_shows_it():
    out = run_app(preview=_batch(100), steps=[["click", "k1-f73"]])
    assert [row["id"] for row in out["list"] if row["current"]] == ["f73"]
    assert out["fields"]["box_1"]["values"][0]["value"] == "73"


@needs_node
def test_needs_review_lists_only_k1s_with_something_to_check():
    batch = _batch(100, flagged={40, 73}) + [k1("f101", problems=["Unreadable"])]
    out = run_app(preview=batch, steps=[["click", "filter-review"]])
    assert [row["id"] for row in out["list"]] == ["f40", "f73", "f101"]
    assert out["list"][0]["current"]


@needs_node
def test_a_fixed_k1_stays_listed_until_another_is_opened():
    batch = _batch(5, flagged={2, 4})
    fix = [["click", "filter-review"], ["edit", "v-box_1", "99"]]
    out = run_app(preview=batch, steps=fix)
    assert [row["id"] for row in out["list"]] == ["f2", "f4"]
    assert "No warnings" in out["list"][0]["text"]
    out = run_app(preview=batch, steps=fix + [["click", "k1-f4"]])
    assert [row["id"] for row in out["list"]] == ["f4"]


# -------------------------------------------------------- going to the warnings

THREE = [k1("f1"), k1("f2", fields={"box_1": value("1"), "box_5": value("5"), "capital_ending": value("9")},
                      notes=[("capital_ending", "Third."), (None, "Whole K-1."), ("box_5", "Second.")])]


@needs_node
@pytest.mark.parametrize("clicks, focus, position", [
    (["count-f2"], "", "1 of 3"), (["count-f2", "warning-next"], "v-box_5", "2 of 3"),
    (["count-f2", "warning-next", "warning-next"], "v-capital_ending", "3 of 3"),
    (["count-f2", "warning-next", "warning-next", "warning-next"], "", "1 of 3"),
    (["count-f2", "warning-prev"], "v-capital_ending", "3 of 3"),
    (["k1-f2", "warning-next"], "", "1 of 3"),
    (["count-f2", "warning-next", "warning-first"], "", "1 of 3"),
])
def test_the_warning_count_jumps_and_next_and_previous_follow_the_screen(clicks, focus, position):
    out = run_app(preview=THREE, steps=[step for c in clicks for step in (["click", c], ["settle"])])
    assert [row["id"] for row in out["list"] if row["current"]] == ["f2"]
    assert (out["focus"], out["warningNav"]) == (focus, f"3 warnings Previous Next {position}")


@needs_node
def test_next_after_a_fix_goes_to_the_warning_that_took_its_place():
    out = run_app(preview=THREE, steps=[["click", "count-f2"], ["settle"], ["click", "warning-next"], ["settle"],
                                        ["edit", "v-box_5", "55"], ["click", "warning-next"], ["settle"]])
    assert (out["focus"], out["warningNav"]) == ("v-capital_ending", "2 warnings Previous Next 2 of 2")


@needs_node
def test_sections_are_split_into_two_fixed_columns_in_form_order():
    out = run_app(preview=[k1(fields=_all_fields())])
    assert out["columns"] == [["Partnership", "Partner", "Income"], ["Deductions and other",
        "Share of profit, loss and capital", "Capital account", "Liabilities", "Built-in gain or loss"]]
    out = run_app(preview=[k1(fields=_all_fields())], steps=[["check", "show-empty", True]])
    assert list(out["fields"])[:2] == ["partnership_ein", "partnership_name"]


# ----------------------------------------------------------------- going back

EDITED = [["edit", "v-box_1", "99"], ["click", "btn-review-back"]]
OTHER = [["choose", [{"name": "new.pdf"}]]]


@needs_node
@pytest.mark.parametrize("back", ["btn-review-back", "step-upload"])
@pytest.mark.parametrize("forward", ["btn-process", "step-review"])
def test_back_and_forward_keeps_files_and_corrections_without_reading_again(back, forward):
    out = run_app(preview=_batch(3), files=["a.pdf"], steps=[
        ["click", "k1-f2"], ["edit", "v-box_1", "99"], ["click", back], ["click", forward]])
    assert (out["screen"], out["uploads"], out["dialog"]) == ("review", 1, None)
    assert [row["id"] for row in out["list"] if row["current"]] == ["f2"]
    assert out["fields"]["box_1"]["values"][0]["value"] == "99"


@needs_node
def test_upload_still_lists_the_files_after_going_back():
    out = run_app(preview=_batch(1), files=["a.pdf"], steps=EDITED)
    assert (out["screen"], out["fileList"], out["processText"]) == ("upload", ["a.pdf 2 KB Remove"], "Continue to review")
    assert out["steps"] == ["review"]


@needs_node
@pytest.mark.parametrize("forward", ["btn-process", "step-review"])
def test_changed_files_ask_before_clearing_corrections(forward):
    out = run_app(preview=_batch(1), files=["a.pdf"], steps=EDITED + OTHER + [["click", forward]])
    assert (out["screen"], out["uploads"]) == ("upload", 1)
    assert out["dialog"].endswith("That clears the 1 correction you made.")
    kept = run_app(preview=_batch(1), files=["a.pdf"], steps=EDITED + OTHER + [["click", forward], ["click", "btn-keep"]])
    assert (kept["screen"], kept["uploads"], kept["dialog"]) == ("upload", 1, None)
    cleared = run_app(preview=_batch(1), files=["a.pdf"], steps=EDITED + OTHER + [["click", forward], ["click", "btn-clear"]])
    assert (cleared["screen"], cleared["uploads"]) == ("review", 2)


@needs_node
def test_after_keeping_corrections_the_old_files_lead_straight_back():
    out = run_app(preview=_batch(1), files=["a.pdf"], steps=EDITED + OTHER + [
        ["click", "btn-process"], ["click", "btn-keep"], ["remove", 1], ["click", "btn-process"]])
    assert (out["screen"], out["uploads"]) == ("review", 1)
    assert out["fields"]["box_1"]["values"][0]["value"] == "99"


@needs_node
def test_changed_files_without_corrections_are_read_without_asking():
    out = run_app(preview=_batch(1), files=["a.pdf"], steps=[["click", "btn-review-back"], *OTHER, ["click", "btn-process"]])
    assert (out["screen"], out["uploads"], out["dialog"]) == ("review", 2, None)


@needs_node
def test_finished_steps_are_clickable_and_later_ones_are_not():
    assert run_app(start=False)["steps"] == []
    assert run_app(preview=_batch(1))["steps"] == ["upload"]
    out = run_app(preview=_batch(1), steps=[["click", "btn-to-export"]])
    assert out["steps"] == ["upload", "review"]
    out = run_app(preview=_batch(1), steps=[["click", "btn-to-export"], ["click", "step-review"]])
    assert out["screen"] == "review"


# ------------------------------------------------------------------ saving

@needs_node
@pytest.mark.parametrize("failure, message", [
    (404, "Not saved. The earlier value is shown."), ("offline", "Not saved. The app isn't responding.")])
def test_a_refused_edit_goes_back_and_says_so(failure, message):
    out = run_app(preview=_batch(1), steps=[["edit", "v-box_1", "99"]], failing={"/edit": failure})
    field = out["fields"]["box_1"]
    assert field["values"][0]["value"] == "1"
    assert field["values"][0]["state"] == ["rejected"]
    assert field["valueNotes"] == ["Not saved. The earlier value is shown."]
    assert out["messages"]["save-status"].startswith(message)


@needs_node
def test_text_being_typed_in_the_next_field_survives_a_save():
    fields = {"box_1": value("1"), "box_2": value("2")}
    out = run_app(preview=[k1(fields=fields)], steps=[
        ["type", "v-box_1", "10"], ["type", "v-box_2", "2,00"], ["settle"]])
    assert out["posts"] == [{"file_id": "f1", "field_key": "box_1", "value": "10"}]
    assert out["focus"] == "v-box_2"
    assert out["fields"]["box_2"]["values"][0]["value"] == "2,00"


@needs_node
def test_an_edit_is_saved_to_its_own_k1_when_another_is_opened():
    out = run_app(preview=_batch(3), steps=[["type", "v-box_1", "99"], ["click", "k1-f3"], ["settle"]])
    assert [p["file_id"] for p in out["posts"]] == ["f1"]
    assert out["fields"]["box_1"]["values"][0]["value"] == "3"


@needs_node
def test_a_refused_edit_is_reported_even_after_opening_another_k1():
    out = run_app(preview=_batch(3), failing={"/edit": 500}, steps=[
        ["type", "v-box_1", "99"], ["blur", "v-box_1"], ["click", "k1-f3"], ["settle"]])
    assert out["messages"]["review-alert"] == "A change to Test Partner 1 was not saved: 99"
    assert out["fields"]["box_1"]["values"][0] == {"id": "v-box_1", "value": "3", "readOnly": False, "state": []}


@needs_node
def test_the_page_is_not_redrawn_while_the_mouse_is_down():
    """Otherwise the click that ends an edit would land on a removed button."""
    steps = [["type", "v-box_1", "99"], ["pointer", "down"], ["blur", "v-box_1"]]
    held = run_app(preview=_batch(1), steps=steps, stopWaiting=True)
    assert "saved" not in held["fields"]["box_1"]["values"][0]["state"]
    released = run_app(preview=_batch(1), steps=steps + [["pointer", "up"]])
    assert "saved" in released["fields"]["box_1"]["values"][0]["state"]


@needs_node
def test_escape_puts_the_value_back():
    out = run_app(preview=_batch(1), steps=[["type", "v-box_1", "99"], ["key", "v-box_1", "Escape"]])
    assert out["posts"] == []
    assert out["fields"]["box_1"]["values"][0]["value"] == "1"


@needs_node
def test_the_second_of_two_equal_codes_is_the_one_saved():
    fields = {"box_20": [value("1", code="Z"), value("2", code="Z")]}
    out = run_app(preview=[k1(fields=fields)], steps=[["edit", "v-box_20-1", "5"]])
    assert out["posts"] == [{"file_id": "f1", "field_key": "box_20", "code": "Z", "occurrence": 1, "value": "5"}]
    assert [v["value"] for v in out["fields"]["box_20"]["values"]] == ["1", "5"]


# ------------------------------------------------------------- adding a code

NO_CODE = ("box_14", "Found 31,950 with no code letter. Check the PDF and add the code by hand.")


def _add_code(code, amount, box_14=(), **kw):
    return run_app(preview=[k1(fields={"box_14": list(box_14)}, notes=[NO_CODE])], steps=[
        ["click", "open-box_14"], ["type", "code-box_14", code], ["type", "amount-box_14", amount],
        ["click", "add-box_14"]], **kw)


@needs_node
def test_a_missing_code_can_be_added():
    out = _add_code("a", "31,950")
    assert out["posts"] == [{"file_id": "f1", "field_key": "box_14", "code": "A", "value": "31,950"}]
    field = out["fields"]["box_14"]
    assert (field["values"][0]["code"], field["values"][0]["value"], field["notes"]) == ("A", "31,950", [])
    assert out["focus"] == "open-box_14"


@needs_node
@pytest.mark.parametrize("code, amount, message", [
    ("", "31,950", "Enter the letter code, such as A or ZZ."), ("4", "31,950", "Enter the letter code, such as A or ZZ."),
    ("A", "", "Enter the amount."), ("A", "—", "Enter the amount."),
    ("C", "5", "Code C is already listed. Change it there."),
])
def test_an_incomplete_code_is_not_saved(code, amount, message):
    out = _add_code(code, amount, box_14=[value("1", code="C")])
    assert out["posts"] == []
    assert out["fields"]["box_14"]["valueNotes"] == [message]
    assert out["fields"]["box_14"]["notes"] == [NO_CODE[1]]


# ------------------------------------------------------------------- export

@needs_node
def test_export_says_how_many_k1s_are_ready_and_still_need_review():
    out = run_app(preview=_batch(3, flagged={2}) + [k1("f4", problems=["Unreadable"])],
                  steps=[["click", "btn-to-export"]])
    assert (out["screen"], out["step"]) == ("export", ["step-export"])
    assert out["messages"]["export-summary"] == "3 K-1s ready to export."
    assert out["messages"]["export-warning"].startswith("2 K-1s still need review.")
