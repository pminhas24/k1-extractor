from extractor.page_grouper import group_pages, is_k1_header_page, PageGroup
from tests.conftest import make_word


def test_is_k1_header_page_true(k1_header_words):
    assert is_k1_header_page(k1_header_words) is True


def test_is_k1_header_page_false_for_continuation(continuation_page_words):
    assert is_k1_header_page(continuation_page_words) is False


def test_single_page_pdf_gives_one_group(k1_header_words):
    pages = [(0, k1_header_words)]
    groups = group_pages(pages)
    assert len(groups) == 1
    assert groups[0].main_page_index == 0
    assert groups[0].continuation_page_indices == []


def test_two_k1_pages_gives_two_groups(k1_header_words):
    pages = [(0, k1_header_words), (1, k1_header_words)]
    groups = group_pages(pages)
    assert len(groups) == 2


def test_continuation_page_attached_to_preceding_k1(k1_header_words, continuation_page_words):
    pages = [(0, k1_header_words), (1, continuation_page_words)]
    groups = group_pages(pages)
    assert len(groups) == 1
    assert groups[0].continuation_page_indices == [1]


def test_two_k1s_each_with_continuation(k1_header_words, continuation_page_words):
    pages = [
        (0, k1_header_words),
        (1, continuation_page_words),
        (2, k1_header_words),
        (3, continuation_page_words),
        (4, continuation_page_words),
    ]
    groups = group_pages(pages)
    assert len(groups) == 2
    assert groups[0].continuation_page_indices == [1]
    assert groups[1].continuation_page_indices == [3, 4]
