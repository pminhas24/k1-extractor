"""GOAL item (e): every multi_code field (boxes 11, 13, 14, 15, 17, 18, 19 — not just
box_20) extracts as a list of {code, value} pairs, bounded to its own section."""
from unittest.mock import patch, MagicMock

import pytest

from extractor.orchestrator import extract_k1
from extractor.field_map import FIELD_MAP
from extractor.models import FieldValue
from tests.conftest import form_top, make_word

MULTI_CODE_BOXES = ["box_11", "box_13", "box_14", "box_15", "box_17", "box_18", "box_19"]


def _make_mock_page(words):
    page = MagicMock()
    page.extract_words.return_value = words
    return page


def _label_words(label, top):
    """Lay out a label's tokens left-to-right starting at x=36, no overlap."""
    words = []
    x = 36
    for token in label.split():
        w = make_word(token, x, top)
        words.append(w)
        x = w["x1"] + 8
    return words


def _extract(words):
    mock_pdf = MagicMock()
    mock_pdf.pages = [_make_mock_page(form_top() + words)]
    with patch("extractor.orchestrator.pdfplumber") as mock_plumber:
        mock_plumber.open.return_value.__enter__.return_value = mock_pdf
        return extract_k1("fake.pdf")


@pytest.mark.parametrize("box_key", MULTI_CODE_BOXES)
def test_multi_code_box_extracts_list_of_pairs(box_key):
    label = FIELD_MAP[box_key]["label"]
    words = _label_words(label, 100) + [
        make_word("Z", 46, 120),
        make_word("12,000", 420, 120),
    ]
    result = _extract(words)
    got = [(mc.code, mc.value) for mc in result.fields[box_key]]
    assert got == [("Z", "12,000")]


@pytest.mark.parametrize("box_key", MULTI_CODE_BOXES)
def test_multi_code_box_empty_section_returns_empty_list(box_key):
    label = FIELD_MAP[box_key]["label"]
    words = _label_words(label, 100)
    result = _extract(words)
    assert result.fields[box_key] == []


def test_adjacent_multi_code_sections_do_not_leak_into_each_other():
    """box_14 immediately followed by box_15 on the page: box_14's codes must stop
    at box_15's label, and box_15 must not see box_14's codes."""
    words = (
        _label_words(FIELD_MAP["box_14"]["label"], 100)
        + [make_word("A", 46, 120), make_word("5,500", 420, 120)]
        + _label_words(FIELD_MAP["box_15"]["label"], 140)
        + [make_word("B", 46, 160), make_word("800", 420, 160)]
    )
    result = _extract(words)
    box14 = [(mc.code, mc.value) for mc in result.fields["box_14"]]
    box15 = [(mc.code, mc.value) for mc in result.fields["box_15"]]
    assert box14 == [("A", "5,500")]
    assert box15 == [("B", "800")]


def test_absent_multi_code_box_is_not_found_field_value():
    """When the box's label never appears at all, it's a plain not_found FieldValue,
    not an empty list — 'empty' only applies once the label is present."""
    result = _extract([])
    fv = result.fields["box_14"]
    assert isinstance(fv, FieldValue)
    assert fv.confidence == "not_found"
