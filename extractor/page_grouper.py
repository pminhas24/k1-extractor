from typing import NamedTuple

_K1_HEADER_MARKERS = ["Schedule K-1", "Form 1065", "K-1"]


class PageGroup(NamedTuple):
    main_page_index: int
    continuation_page_indices: list
    partner_ein: str
    partner_name: str


def _words_to_text(words: list) -> str:
    return " ".join(w["text"] for w in words)


def is_k1_header_page(words: list) -> bool:
    """Return True if the page looks like a K-1 main header page."""
    text = _words_to_text(words)
    # Require at least two markers to avoid false positives on continuation pages
    # that may reference the form name.
    hits = sum(1 for m in _K1_HEADER_MARKERS if m in text)
    return hits >= 2


def _extract_ein_from_words(words: list) -> str:
    """Best-effort EIN extraction: find text matching XX-XXXXXXX pattern."""
    import re
    text = _words_to_text(words)
    match = re.search(r"\b\d{2}-\d{7}\b", text)
    return match.group(0) if match else ""


def _extract_partner_name_from_words(words: list) -> str:
    """Return the text of the first 'long' word cluster on the page as a proxy for partner name.
    This is intentionally rough — the field_extractor does the precise extraction."""
    texts = [w["text"] for w in words if len(w["text"]) > 3 and w["text"].isalpha()]
    return " ".join(texts[:3]) if texts else ""


def group_pages(pages: list) -> list:
    """
    Group pages into K-1 units.

    pages: list of (page_index, words) tuples in document order.
    Returns: list of PageGroup.
    """
    groups = []
    current_group = None

    for page_index, words in pages:
        if is_k1_header_page(words):
            if current_group is not None:
                groups.append(current_group)
            current_group = PageGroup(
                main_page_index=page_index,
                continuation_page_indices=[],
                partner_ein=_extract_ein_from_words(words),
                partner_name=_extract_partner_name_from_words(words),
            )
        else:
            if current_group is None:
                # PDF starts with a continuation page — create a placeholder group.
                current_group = PageGroup(
                    main_page_index=page_index,
                    continuation_page_indices=[],
                    partner_ein="",
                    partner_name="",
                )
            else:
                current_group = PageGroup(
                    main_page_index=current_group.main_page_index,
                    continuation_page_indices=current_group.continuation_page_indices + [page_index],
                    partner_ein=current_group.partner_ein,
                    partner_name=current_group.partner_name,
                )

    if current_group is not None:
        groups.append(current_group)

    return groups
