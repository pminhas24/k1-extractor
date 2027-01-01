"""Pass 2: which pages are K-1s, and which only come with one.

Attachments, statements, instructions and cover letters all mention "Schedule K-1
(Form 1065)", so the title proves nothing. The first page of the form is known by
what only the form prints: its lettered items (A, B, E, F ...) together with its
boxes. A page that has some of that but not enough is "unclear": it never starts a
partner, and the reader is told to look at it.
"""
import re
from typing import NamedTuple

from extractor.field_extractor import MARK_TEXTS, find_all_label_positions, find_field_label
from extractor.field_map import FIELD_MAP

FORM, UNCLEAR, OTHER = "form", "unclear", "other"

# How each lettered item starts, over the years the form has been used.
_ITEMS = {
    "A": ["Partnership's employer identification number"],
    "B": ["Partnership's name, address"],
    "C": ["IRS center where"],
    "D": ["Check if this is a publicly traded"],
    "E": ["Partner's SSN or TIN", "Partner's identifying number"],
    "F": ["Name, address, city", "Partner's name, address"],
    "G": ["General partner or LLC"],
    "J": ["Partner's share of profit"],
    "K": ["Partner's share of liabilities"],
    "K1": ["Partner's share of liabilities"],
}
_LETTER_GAP = 40.0       # an item's letter is at most this far left of its text
_HEADING_BOTTOM = 75.0   # titles are above this; Part III amounts start below it
_ATTACHMENT_WORDS = frozenset({
    "statement", "statements", "supplemental", "supplementary", "supplement", "attachment", "attachments",
    "stmt", "stmts", "detail", "details", "continuation", "continued", "worksheet", "worksheets",
    "footnote", "footnotes", "supporting", "summary"})


class PageGroup(NamedTuple):
    main_page_index: int
    continuation_page_indices: list      # attachments after the form
    partner_ein: str
    partner_name: str
    leading_page_indices: list = []      # pages before the first form
    unclear_page_indices: list = []      # those of the pages above that may be a form
    kind: str = FORM                     # how sure we are about the main page


def _words_to_text(words: list) -> str:
    return " ".join(w["text"] for w in words)


def _lettered_items(words: list) -> set:
    """Letters of the form's items printed with their letter in front. The letter must
    start its line: "Item E - Partner's SSN" only refers to the item."""
    def starts_item(w, bbox):
        between_or_before = [
            v for v in words if v is not w and v["text"] not in MARK_TEXTS and abs(v["top"] - w["top"]) < 5
            and (w["x1"] <= v["x0"] < bbox["x0"] - 1 or 0 <= w["x0"] - v["x1"] <= _LETTER_GAP)]
        return (0 <= bbox["x0"] - w["x1"] <= _LETTER_GAP and abs(w["top"] - bbox["top"]) < 5
                and not between_or_before)

    found = set()
    for letter, starts in _ITEMS.items():
        tokens = [w for w in words if w["text"].rstrip(".") == letter]
        if tokens and any(starts_item(w, bbox) for start in starts
                          for bbox in find_all_label_positions(words, start) for w in tokens):
            found.add(letter)
    return found


def _boxes(words: list) -> tuple:
    """(box, capital and liability labels on the page, how many have their box number in front)."""
    labels = numbered = 0
    for key, field_def in FIELD_MAP.items():
        # Box 21 was added to the map later; attachments about foreign taxes print its
        # label too, so it says nothing about what kind of page this is.
        if not key.startswith(("box_", "capital_", "liability_")) or "reader" in field_def or key == "box_21":
            continue
        bbox = find_field_label(words, field_def)
        if bbox is None:
            continue
        labels += 1
        number = key.removeprefix("box_")
        numbered += any(w["text"].lower() == number and 0 <= bbox["x0"] - w["x1"] <= 25
                        and abs(w["top"] - bbox["top"]) < 3 for w in words)
    return labels, numbered


def page_kind(words: list) -> str:
    """FORM, UNCLEAR or OTHER for one page."""
    text = re.sub(r"[‐-―−]", "-", _words_to_text(words)).lower()
    items = _lettered_items(words)
    labels, numbered = _boxes(words)
    other_form = "form 8865" in text       # its own Schedule K-1 looks the same
    title = "schedule k-1" in text and "1065" in text
    heading = any(w["top"] < _HEADING_BOTTOM and _ATTACHMENT_WORDS & set(re.split(r"[^a-z]+", w["text"].lower()))
                  for w in words)
    # Practically the whole form is there. A partnership's own name can hold a word
    # like "Summary", so with every box printed the heading doesn't matter.
    if len(items) >= 5 and numbered >= (15 if heading else 8) and not other_form:
        return FORM
    # Software that prints only the filled-in lines: all four identity items and the
    # form's "Final K-1" checkbox, which statements don't repeat.
    if (title and {"A", "B", "E", "F"} <= items and "final k-1" in text and labels
            and not heading and not other_form):
        return FORM
    if len(items) >= 3 or (title and (len(items) == 2 or labels >= 5)):
        return UNCLEAR
    return OTHER


# Schedule K-1 of another form. It has other boxes, so it is named and never read.
OTHER_FORMS = ("1120-S", "1041")
_OTHER_TITLE_RE = re.compile(r"\(form (1120-?s|1041)\)")
_TITLE_BOTTOM = 110.0


def other_form(words: list) -> str:
    """"1120-S" or "1041" when this page's heading says it is that form's Schedule K-1."""
    heading = [w for w in words if w["top"] < _TITLE_BOTTOM]
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", _words_to_text(heading)).lower()
    title = _OTHER_TITLE_RE.search(text)
    if "schedule k-1" not in text or not title or "1065" in text:
        return ""
    return "1041" if title.group(1) == "1041" else "1120-S"


def is_k1_header_page(words: list) -> bool:
    """True only on strong evidence that this is the first page of a K-1."""
    return page_kind(words) == FORM


def _extract_ein_from_words(words: list) -> str:
    """Best-effort EIN extraction: find text matching XX-XXXXXXX pattern."""
    match = re.search(r"\b\d{2}-\d{7}\b", _words_to_text(words))
    return match.group(0) if match else ""


def _extract_partner_name_from_words(words: list) -> str:
    """Return the text of the first 'long' word cluster on the page as a proxy for partner name.
    This is intentionally rough — the field_extractor does the precise extraction."""
    texts = [w["text"] for w in words if len(w["text"]) > 3 and w["text"].isalpha()]
    return " ".join(texts[:3]) if texts else ""


def group_pages(pages: list) -> list:
    """
    Group pages into K-1 units. Every page ends up in exactly one group.

    pages: list of (page_index, words) tuples in document order.
    Returns: list of PageGroup. Only a clear form page starts a partner; pages after
    it belong to it, and pages before the first one go to the first partner. Without
    any clear form page there is one group, named after the page that comes closest.
    """
    if not pages:
        return []
    words_of = dict(pages)
    kinds = {index: page_kind(words) for index, words in pages}
    order = [index for index, _ in pages]
    mains = [i for i in order if kinds[i] == FORM]
    if not mains:
        mains = ([i for i in order if kinds[i] == UNCLEAR] or [i for i in order if words_of[i]] or order)[:1]

    groups = []
    for n, main in enumerate(mains):
        end = mains[n + 1] if n + 1 < len(mains) else None
        after = order[order.index(main) + 1: order.index(end) if end is not None else None]
        before = order[:order.index(main)] if n == 0 else []
        groups.append(PageGroup(
            main_page_index=main,
            continuation_page_indices=after,
            partner_ein=_extract_ein_from_words(words_of[main]),
            partner_name=_extract_partner_name_from_words(words_of[main]),
            leading_page_indices=before,
            unclear_page_indices=[i for i in before + after if kinds[i] == UNCLEAR],
            kind=kinds[main],
        ))
    return groups
