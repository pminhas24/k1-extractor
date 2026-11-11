import re

_V_TOLERANCE = 12.0   # points — max vertical offset for same-line check
_H_TOLERANCE = 15.0   # points — horizontal alignment tolerance for "below" search
_MULTI_CODE_RE = re.compile(r"^([A-Z]{1,2})\s+([\d,.()\- ]+)")

# IRS K-1 PDFs use Unicode curly apostrophes; normalise to ASCII before matching.
_APOSTROPHE_NORM = str.maketrans({"‘": "'", "’": "'", "‚": "'", "‛": "'"})

# Matches properly formatted dollar amounts only.
# Requires comma thousand-separators for numbers ≥ 1,000 (rejects bare section numbers
# like "179", "1250", "1231" that appear in IRS label text on adjacent rows).
_AMOUNT_RE = re.compile(r"^\(\d[\d,]*\)$|^-?\d{1,3}(,\d{3})+$|^0$")

# Matches IRS box-number tokens ("1", "9a", "14", "4c", etc.) to filter from fallback results.
# IRS K-1 box numbers run 1-20 and are never "0" — "0" is excluded so a legitimate
# zero-dollar value (a common real value, e.g. an unused capital-account line) is never
# mistaken for a box-number label bleeding through.
_BOX_NUM_RE = re.compile(r"^(?:[1-9]|1[0-9]|20)[a-c]?$", re.IGNORECASE)


def _normalize(text: str) -> str:
    return text.translate(_APOSTROPHE_NORM)


# Real IRS form text attaches trailing punctuation to the last word of a label
# ("partner?", "checked.") that never appears in FIELD_MAP's label strings.
_TRAILING_PUNCT_RE = re.compile(r"[?.,:;]+$")


def find_label_position(words: list, label: str) -> dict | None:
    """Find the bounding box of a label by matching its tokens against consecutive words."""
    label_tokens = [
        _TRAILING_PUNCT_RE.sub("", t) for t in _normalize(label).lower().split()
    ]
    n = len(label_tokens)
    word_texts = [_TRAILING_PUNCT_RE.sub("", _normalize(w["text"]).lower()) for w in words]

    for i in range(len(words) - n + 1):
        if word_texts[i : i + n] == label_tokens:
            span = words[i : i + n]
            return {
                "x0": span[0]["x0"],
                "top": span[0]["top"],
                "x1": span[-1]["x1"],
                "bottom": span[-1]["bottom"],
                "doctop": span[0].get("doctop", span[0]["top"]),
                "words": span,
            }
    return None


def find_value_right(
    words: list, label_bbox: dict, value_type: str = "amount", exclude_word_ids=None,
) -> str:
    """Return the value to the right of label_bbox.

    IRS K-1 form fields are rendered a few points below their printed label text,
    and on the 2-column Part III layout the value cell can start before the label's
    right edge.  We therefore use two passes:

    1. Primary — form-field values: amount-like word to the right of the label's
       left edge, positioned 2-35 pts off the label's centre-line (typical for
       rendered form fields).  Sorted by y-proximity so the box's own value wins
       over values from adjacent rows.  Amount fields only — text fields (free-text
       answers like Item I1's entity type) are never rendered offset below the
       label, so this pass is skipped for them.

    2. Fallback — same-line text, strictly past the label's right edge on the same
       horizontal line.

       - value_type="amount": only dollar-amount-shaped words qualify (same
         pattern as pass 1). This is what stops a bare, non-comma-formatted
         box-number token from a neighbouring label (e.g. "21" leaking from a
         nearby "21 Foreign taxes paid or accrued" label) from ever being read as
         a dollar value — box_num filtering alone doesn't generalize past 20.
       - value_type="text": all same-line words are joined left-to-right (EINs,
         free-text answers like "Single-member LLC", etc.), excluding bare
         box-number tokens so an adjacent box's label number doesn't bleed in.

    exclude_word_ids: optional set of id(word) for words known to belong to
    OTHER fields' labels (e.g. a neighbouring box's label sitting on the same
    row in a two-column layout). Excluded from text-value candidates so a
    label from box N+1 can't be read as part of box N's free-text answer.
    """
    label_mid_y = (label_bbox["top"] + label_bbox["bottom"]) / 2

    if value_type == "amount":
        # Pass 1: form-field amounts (value cell is usually just below the printed label)
        # Lower bound 0.5 excludes exact-same-line label words (y_diff≈0).
        # Upper bound 10.0 captures the ~6 pt offset typical for IRS K-1 form fields
        # while staying below the ~11-18 pt cross-row distance to the next box's value,
        # preventing bleed into adjacent boxes.
        form_candidates = [
            w for w in words
            if w["x0"] > label_bbox["x0"]
            and 0.5 < abs((w["top"] + w["bottom"]) / 2 - label_mid_y) < 10.0
            and _AMOUNT_RE.match(w["text"])
            and not _BOX_NUM_RE.match(w["text"])
        ]
        if form_candidates:
            return min(
                form_candidates,
                key=lambda w: (abs((w["top"] + w["bottom"]) / 2 - label_mid_y), w["x0"]),
            )["text"]

        # Pass 2: same-line dollar-amount word strictly right of the label.
        same_line = [
            w for w in words
            if w["x0"] > label_bbox["x1"]
            and abs((w["top"] + w["bottom"]) / 2 - label_mid_y) < _V_TOLERANCE
            and _AMOUNT_RE.match(w["text"])
        ]
        return min(same_line, key=lambda w: w["x0"])["text"] if same_line else ""

    # value_type="text": same-line words strictly right of the label, joined in
    # reading order. Bare box-number tokens are excluded so an adjacent box's
    # label number doesn't bleed into a text answer.
    #
    # _V_TOLERANCE is a loose net (tuned for amount fields' baseline jitter) —
    # on tightly-spaced real-form layouts the next visual row can fall inside
    # it. So candidates are first gathered loosely, then narrowed to the one
    # row nearest the label (words within 3pt of that row's own top), the same
    # line-grouping tolerance find_value_below uses.
    exclude_word_ids = exclude_word_ids or frozenset()
    candidates = [
        w for w in words
        if w["x0"] > label_bbox["x1"]
        and abs((w["top"] + w["bottom"]) / 2 - label_mid_y) < _V_TOLERANCE
        and not _BOX_NUM_RE.match(w["text"])
        and id(w) not in exclude_word_ids
    ]
    if not candidates:
        return ""
    nearest = min(candidates, key=lambda w: abs((w["top"] + w["bottom"]) / 2 - label_mid_y))
    same_line = sorted(
        [w for w in candidates if abs(w["top"] - nearest["top"]) < 3],
        key=lambda w: w["x0"],
    )
    return " ".join(w["text"] for w in same_line)


def find_value_below(words: list, label_bbox: dict) -> str:
    """Return all words on the first line directly below label_bbox (horizontally aligned)."""
    candidates = [
        w for w in words
        if w["top"] > label_bbox["bottom"]
        and w["x0"] >= label_bbox["x0"] - _H_TOLERANCE
        and w["x1"] <= label_bbox["x1"] + _H_TOLERANCE
    ]
    if not candidates:
        return ""
    nearest_top = min(candidates, key=lambda w: w["top"])["top"]
    same_line = sorted(
        [w for w in candidates if abs(w["top"] - nearest_top) < 3],
        key=lambda w: w["x0"],
    )
    return " ".join(w["text"] for w in same_line)


def _words_to_lines(words: list) -> list:
    """Group words into lines sorted top-to-bottom, left-to-right."""
    if not words:
        return []
    sorted_words = sorted(words, key=lambda w: (round(w["top"]), w["x0"]))
    lines = []
    current_line = [sorted_words[0]]
    for word in sorted_words[1:]:
        if abs(word["top"] - current_line[-1]["top"]) < 8:
            current_line.append(word)
        else:
            lines.append(" ".join(w["text"] for w in current_line))
            current_line = [word]
    lines.append(" ".join(w["text"] for w in current_line))
    return lines


def extract_multi_code_pairs(section_words: list) -> list:
    """
    Extract code-value pairs from a multi-code field's section (e.g. boxes 11, 13,
    14, 15, 17, 18, 19, 20).

    Expects words already bounded to that field's section (below its label, and
    above the next field's label, so codes never bleed across boxes).
    Returns list of {'code': str, 'value': str}.
    """
    results = []
    for line in _words_to_lines(section_words):
        match = _MULTI_CODE_RE.match(line.strip())
        if match:
            results.append({
                "code": match.group(1),
                "value": match.group(2).strip(),
            })
    return results
