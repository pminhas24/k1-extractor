"""partner_type on the 2025 IRS Schedule K-1 (Form 1065).

From the 2025 form on, "General partner or LLC member-manager / Limited partner
or other LLC member" is Item G and is answered with two checkboxes, not free
text after an Item H label. The old "H General partner or LLC" label never
matched the 2025 form, so partner_type silently came back not_found.

These tests cover:
  - the pure Item G reader on word dicts + checkbox dicts (unit level),
  - the real 2025 IRS form in tests/pdfs/test_k1_partner3.pdf, where neither
    Item G box is marked, so the extractor must say so with a clear warning,
  - generated 2025-layout fixtures where one box IS marked (a drawn "X" in
    one, a checked form-field widget in the other).

All identifiers in generated fixtures are synthetic (GOAL.md constraint 3).
"""
import os
from types import SimpleNamespace

import pytest

from extractor.checkboxes import collect_checkboxes
from extractor.field_extractor import read_item_g, ITEM_G_GENERAL, ITEM_G_LIMITED
from extractor.field_map import FIELD_MAP
from extractor.orchestrator import extract_k1
from tests.conftest import make_word
from tests.js_app import needs_node, run_app

PDF_DIR = os.path.join(os.path.dirname(__file__), "pdfs")

ROW = 300


def _item_g_words(mark_word=None):
    """Item G row as on the 2025 form: G, General option text, Limited option text."""
    words = [
        make_word("G", 36, ROW, x1=43, bottom=ROW + 8),
        make_word("General", 72, ROW, x1=96, bottom=ROW + 8),
        make_word("partner", 98, ROW, x1=120, bottom=ROW + 8),
        make_word("or", 122, ROW, x1=129, bottom=ROW + 8),
        make_word("LLC", 131, ROW, x1=144, bottom=ROW + 8),
        make_word("Limited", 194, ROW, x1=217, bottom=ROW + 8),
        make_word("partner", 219, ROW, x1=242, bottom=ROW + 8),
        make_word("or", 244, ROW, x1=250, bottom=ROW + 8),
        make_word("other", 252, ROW, x1=268, bottom=ROW + 8),
        make_word("LLC", 270, ROW, x1=283, bottom=ROW + 8),
        make_word("member-manager", 72, ROW + 9, x1=128, bottom=ROW + 17),
        make_word("member", 194, ROW + 9, x1=220, bottom=ROW + 17),
    ]
    if mark_word is not None:
        # Tax software often prints an "X" inside the box, which lands in the
        # word stream between "G" and "General".
        words.insert(1, mark_word)
    return words


def _box(x0, checked=None):
    return {"x0": x0, "x1": x0 + 8, "top": ROW - 1, "bottom": ROW + 7,
            "doctop": ROW - 1, "checked": checked}


GENERAL_BOX_X = 57.6
LIMITED_BOX_X = 180.0


def _boxes(general=None, limited=None):
    return {"boxes": [_box(GENERAL_BOX_X, general), _box(LIMITED_BOX_X, limited)],
            "marks": []}


# ---------------------------------------------------------------- field map

def test_partner_type_label_is_item_g_with_legacy_item_h_fallback():
    assert FIELD_MAP["partner_type"]["label"] == "G General partner or LLC"
    assert "H General partner or LLC" in FIELD_MAP["partner_type"]["legacy_labels"]


# ---------------------------------------------------------------- unit: reader

def test_no_item_g_label_returns_none_so_legacy_path_runs():
    words = [make_word("H", 36, ROW), make_word("General", 50, ROW)]
    assert read_item_g(words, _boxes()) is None


def test_general_checked_via_widget():
    got = read_item_g(_item_g_words(), _boxes(general=True, limited=False))
    assert got["status"] == "checked"
    assert got["value"] == ITEM_G_GENERAL


def test_limited_checked_via_widget():
    got = read_item_g(_item_g_words(), _boxes(general=False, limited=True))
    assert got["status"] == "checked"
    assert got["value"] == ITEM_G_LIMITED


def test_mark_glyph_inside_drawn_box_counts_as_checked():
    mark = make_word("X", 59.5, ROW, x1=64, bottom=ROW + 7)
    checkboxes = _boxes()
    checkboxes["marks"] = [mark]
    got = read_item_g(_item_g_words(mark_word=mark), checkboxes)
    assert got["status"] == "checked"
    assert got["value"] == ITEM_G_GENERAL


def test_mark_word_without_drawn_box_counts_as_checked():
    """Flattened output with no box graphics: just an X left of the option."""
    mark = make_word("X", 183, ROW, x1=188, bottom=ROW + 7)
    words = _item_g_words()
    words.insert(5, mark)  # reading order: ... LLC X Limited ...
    got = read_item_g(words, {"boxes": [], "marks": []})
    assert got["status"] == "checked"
    assert got["value"] == ITEM_G_LIMITED


def test_neither_box_marked():
    got = read_item_g(_item_g_words(), _boxes(general=False, limited=False))
    assert got["status"] == "none"
    assert got["value"] == ""


def test_both_boxes_marked_is_not_guessed():
    got = read_item_g(_item_g_words(), _boxes(general=True, limited=True))
    assert got["status"] == "both"
    assert got["value"] == ""


def test_no_boxes_and_no_marks_is_unreadable():
    got = read_item_g(_item_g_words(), {"boxes": [], "marks": []})
    assert got["status"] == "unreadable"
    assert got["value"] == ""


def test_mark_in_another_row_is_ignored():
    stray = make_word("X", 59.5, ROW + 40, x1=64, bottom=ROW + 47)
    checkboxes = _boxes()
    checkboxes["marks"] = [stray]
    got = read_item_g(_item_g_words(), checkboxes)
    assert got["status"] == "none"


# ---------------------------------------------------------------- end to end

def _warning_for_partner_type(result):
    return [w for w in result.warnings if w.startswith("partner_type:")]


def test_real_2025_irs_form_with_no_item_g_box_marked_warns_clearly():
    """tests/pdfs/test_k1_partner3.pdf is the 2025 IRS fillable K-1 with test
    data. Neither Item G box is marked, so the extractor must not guess and
    must not fall back to a generic not-found: it flags the field for review
    and names Item G in the warning."""
    result = extract_k1(os.path.join(PDF_DIR, "test_k1_partner3.pdf"))

    assert result.errors == []
    assert result.tax_year == "2025"
    fv = result.fields["partner_type"]
    assert fv.value == ""
    assert fv.confidence == "low"

    warnings = _warning_for_partner_type(result)
    assert len(warnings) == 1
    assert "Item G" in warnings[0]
    assert "neither" in warnings[0].lower()
    assert not any(w.startswith("not_found: partner_type") for w in result.warnings)


@pytest.mark.parametrize("filename,expected", [
    ("item_g_2025_general_x.pdf", ITEM_G_GENERAL),
    ("item_g_2025_limited_widget.pdf", ITEM_G_LIMITED),
])
def test_generated_2025_layout_reads_checked_box(filename, expected):
    path = os.path.join(PDF_DIR, filename)
    assert os.path.exists(path), f"fixture missing: {filename} (run generate_fixtures.py)"

    result = extract_k1(path)

    assert result.errors == []
    assert result.tax_year == "2025"
    assert result.fields["partner_type"].value == expected
    assert result.fields["partner_type"].confidence != "not_found"
    assert _warning_for_partner_type(result) == []
    # Item I1 still reads independently of Item G.
    assert result.fields["entity_type"].value == "Domestic LLC"


# ---------------------------------------------------------------- UI

@needs_node
def test_review_screen_shows_the_item_g_warning_beside_the_field():
    """The Item G warning must be visible in the app, not only in Excel."""
    from app import _result_to_dict
    from form_labels import review_notes

    row = _result_to_dict(extract_k1(os.path.join(PDF_DIR, "test_k1_partner3.pdf")))
    out = run_app(preview=[{**row, "file_id": "f1", "problems": [], "notes": review_notes(row["warnings"], row["fields"])}])
    field = out["fields"]["partner_type"]
    assert field["flagged"]
    assert field["values"][0]["value"] == ""
    assert "neither checkbox is marked" in field["notes"][0]


@pytest.mark.parametrize("what", ["images", "annots"])
def test_a_picture_or_note_on_a_box_is_not_an_empty_box(what):
    """Someone may have put an X there that holds no text."""
    def square(x0):
        return {"x0": x0, "x1": x0 + 8, "top": ROW - 1, "bottom": ROW + 7, "fill": False}
    on_it = {"x0": LIMITED_BOX_X - 2, "x1": LIMITED_BOX_X + 12, "top": ROW - 3, "bottom": ROW + 9,
             "data": {"Subtype": "FreeText"}}
    page = SimpleNamespace(initial_doctop=0, rects=[square(GENERAL_BOX_X), square(LIMITED_BOX_X)], annots=[], chars=[],
                           lines=[], curves=[], images=[])
    assert read_item_g(_item_g_words(), collect_checkboxes(page))["status"] == "none"
    setattr(page, what, [on_it])
    assert read_item_g(_item_g_words(), collect_checkboxes(page))["status"] == "unreadable"
