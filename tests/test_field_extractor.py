from extractor.field_extractor import (
    find_label_position,
    find_value_right,
    find_value_below,
    extract_multi_code_pairs,
)
from tests.conftest import make_word


def test_find_label_position_single_word():
    words = [make_word("Royalties", 36, 200)]
    result = find_label_position(words, "Royalties")
    assert result is not None
    assert result["x0"] == 36.0


def test_find_label_position_multi_word(k1_box1_words):
    result = find_label_position(k1_box1_words, "Ordinary business income (loss)")
    assert result is not None
    assert result["x0"] == 36.0


def test_find_label_position_not_found():
    words = [make_word("Royalties", 36, 200)]
    result = find_label_position(words, "Interest income")
    assert result is None


def test_find_value_right_same_line(k1_box1_words):
    label_bbox = find_label_position(k1_box1_words, "Ordinary business income (loss)")
    value = find_value_right(k1_box1_words, label_bbox)
    assert value == "45,230"


def test_find_value_right_no_value():
    words = [make_word("Royalties", 36, 200)]
    label_bbox = find_label_position(words, "Royalties")
    value = find_value_right(words, label_bbox)
    assert value == ""


def test_find_label_position_matches_word_with_trailing_punctuation():
    """Real IRS-form text renders 'partner?' as one word (question mark
    attached); the label text itself has no punctuation. Label matching must
    not require an exact token match against trailing punctuation."""
    words = [
        make_word("What", 57, 399),
        make_word("type", 74, 399),
        make_word("of", 91, 399),
        make_word("entity", 99, 399),
        make_word("is", 117, 399),
        make_word("this", 125, 399),
        make_word("partner?", 141, 399),
    ]
    result = find_label_position(words, "What type of entity is this partner")
    assert result is not None


def test_find_value_right_text_does_not_bleed_into_next_row():
    """On tightly-spaced real-form layouts, the next row can fall inside the
    generous same-line vertical tolerance used for amount fields. Text-field
    extraction must bind to the value's own line, not every word within a
    loose vertical band."""
    words = [
        make_word("employer", 36, 160, bottom=167),
        make_word("identification", 90, 160, bottom=167),
        make_word("number", 180, 160, bottom=167),
        make_word("00-1234567", 250, 160.7, bottom=168.7),
        # Next row down (~10pt lower), well within the old 12pt tolerance.
        make_word("Guaranteed", 334, 170.5, bottom=177.5),
        make_word("payments", 373, 170.5, bottom=177.5),
    ]
    label_bbox = find_label_position(words, "employer identification number")
    value = find_value_right(words, label_bbox, value_type="text")
    assert value == "00-1234567"


def test_find_value_below():
    words = [
        make_word("Interest", 36, 200),
        make_word("income", 80, 200),
        make_word("1,500", 36, 220),
    ]
    label_bbox = find_label_position(words, "Interest income")
    value = find_value_below(words, label_bbox)
    assert value == "1,500"


def test_extract_multi_code_pairs(continuation_page_words):
    codes = extract_multi_code_pairs(continuation_page_words)
    assert any(c["code"] == "Z" for c in codes)
    z_entry = next(c for c in codes if c["code"] == "Z")
    assert z_entry["value"] == "12,000"


def test_extract_multi_code_pairs_empty_section():
    words = [make_word("Other", 36, 200), make_word("information", 70, 200)]
    codes = extract_multi_code_pairs(words)
    assert codes == []


def test_find_value_right_rejects_adjacent_box_number_bleed():
    """Regression: Box 12 (Sec. 179 deduction) has no dollar value on this PDF, but
    Box 21's own label number ("21", from a nearby "21 Foreign taxes paid or accrued"
    label) sits on the same line and used to slip through the same-line fallback
    because _BOX_NUM_RE only excluded box numbers 1-20. A bare, non-comma-formatted
    integer must never be treated as a dollar value for an amount field."""
    words = [
        make_word("Section", 36, 300), make_word("179", 80, 300),
        make_word("deduction", 110, 300),
        make_word("21", 420, 300),  # bleed: Box 21's label number, not a value
    ]
    label_bbox = find_label_position(words, "Section 179 deduction")
    value = find_value_right(words, label_bbox, value_type="amount")
    assert value == ""


def test_find_value_right_amount_field_still_finds_real_value():
    words = [
        make_word("Section", 36, 300), make_word("179", 80, 300),
        make_word("deduction", 110, 300),
        make_word("5,000", 420, 300),
    ]
    label_bbox = find_label_position(words, "Section 179 deduction")
    value = find_value_right(words, label_bbox, value_type="amount")
    assert value == "5,000"


def test_find_value_right_text_field_extracts_multi_word_answer():
    """Regression: Item I1 ("What type of entity is this partner?") answers are
    free text ("Single-member LLC") with no digits, so the old same-line fallback
    (which required a digit in the word) never matched them at all."""
    words = [
        make_word("I1", 36, 300), make_word("What", 60, 300),
        make_word("type", 95, 300), make_word("of", 125, 300),
        make_word("entity", 145, 300), make_word("is", 190, 300),
        make_word("this", 210, 300), make_word("partner", 240, 300),
        make_word("Single-member", 420, 300), make_word("LLC", 500, 300),
    ]
    label_bbox = find_label_position(words, "I1 What type of entity is this partner")
    value = find_value_right(words, label_bbox, value_type="text")
    assert value == "Single-member LLC"
