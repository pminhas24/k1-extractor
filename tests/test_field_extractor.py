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
