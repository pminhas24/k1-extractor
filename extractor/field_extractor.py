import re

from extractor.field_map import FIELD_MAP

_V_TOLERANCE = 12.0   # points — max vertical offset for same-line check
_H_TOLERANCE = 15.0   # points — horizontal alignment tolerance for "below" search
_MAX_WORD_GAP = 30.0  # points — a wider gap on a line separates two columns of text
_WORD_SPACE = 8.0     # points — words this close belong to the same run of text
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
    right_limit: float = float("inf"), found: list | None = None,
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

    right_limit: x where the next column starts (see column_right_limits); a
    text answer never reaches past it.

    found: a list that receives the words of a text answer.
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
        if label_bbox["x1"] < w["x0"] < right_limit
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
    if found is not None:
        found.extend(same_line)
    return " ".join(w["text"] for w in same_line)


def find_form_value_under(words: list, label_bbox: dict, found: list | None = None) -> str:
    """First line of the form field whose box starts right under the label.

    On the 2025 form the item A answer sits on the line below its label, not to
    the right of it. Only typed form-field words count (extractor.form_fields),
    because their field box shows where the answer belongs."""
    top = label_bbox.get("doctop", label_bbox["top"])
    bottom = top + label_bbox["bottom"] - label_bbox["top"]
    under = [
        w for w in words
        if "form_rect" in w
        and w["form_rect"][0] < label_bbox["x1"] and w["form_rect"][2] > label_bbox["x0"]
        and top <= w["form_rect"][1] <= bottom + _V_TOLERANCE
    ]
    if not under:
        return ""
    first = min(under, key=lambda w: (w["form_rect"][1], w["top"], w["x0"]))
    answer = [w for w in under if w["form_line"] == first["form_line"]]
    if found is not None:
        found.extend(answer)
    return " ".join(w["text"] for w in answer)


def text_lines_below(words: list, label_bbox: dict, right_limit: float = float("inf"),
                     bottom_limit: float = float("inf"), form_ids=frozenset(),
                     found: list | None = None) -> list:
    """The printed or typed lines below a label, top to bottom, as (text, cut_off).

    A line starts near the label's left edge and runs to its end, however wide
    the label is, but stops at right_limit (where Part III starts) and at any gap
    too wide to be a space between words. cut_off is True when the text itself
    runs on past right_limit. Text whose middle is below bottom_limit (doctop of
    the next item) belongs to that item and is left out. form_ids: id(word) of
    the form's own labels and box numbers, which never continue a line.
    found: a list that receives each line's words."""
    label_bottom = _mid(label_bbox) + (label_bbox["bottom"] - label_bbox["top"]) / 2
    below = sorted(
        (w for w in words if w.get("doctop", w["top"]) > label_bottom
         and _mid(w) < bottom_limit
         and w["x0"] >= label_bbox["x0"] - _H_TOLERANCE),
        key=lambda w: w.get("doctop", w["top"]),
    )
    rows = []
    for w in below:
        if rows and w.get("doctop", w["top"]) - rows[-1][0].get("doctop", rows[-1][0]["top"]) < 3:
            rows[-1].append(w)
        else:
            rows.append([w])

    lines = []
    for row in rows:
        row.sort(key=lambda w: w["x0"])
        kept, cut_off = [], False
        for w in row:
            # One typed form-field line stays whole, however wide its spaces are.
            same_field = kept and "form_line" in w and w["form_line"] == kept[-1].get("form_line")
            if kept and not same_field and w["x0"] - kept[-1]["x1"] > _MAX_WORD_GAP:
                break
            if not in_column(w, 0, right_limit):
                if id(w) in form_ids:
                    continue
                cut_off = bool(kept) and (
                    w["x0"] < right_limit or w["x0"] - kept[-1]["x1"] <= _WORD_SPACE)
                break
            kept.append(w)
        if kept:
            lines.append((" ".join(w["text"] for w in kept), cut_off))
            if found is not None:
                found.append(kept)
    return lines


def find_value_below(words: list, label_bbox: dict) -> str:
    """The first line of text below label_bbox, or ""."""
    lines = text_lines_below(words, label_bbox)
    return lines[0][0] if lines else ""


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


# ---------------------------------------------------------------------------
# Item G (2025 form): "General partner or LLC member-manager" vs "Limited
# partner or other LLC member" is answered with two checkboxes, so the value
# cannot be read as text to the right of a label. read_item_g decides from the
# checkbox evidence (form-field widgets, drawn boxes, mark glyphs) and never
# guesses when that evidence is missing or contradictory.
# ---------------------------------------------------------------------------

ITEM_G_LABEL = "G General partner or LLC"
ITEM_G_LIMITED_LABEL = "Limited partner or other LLC"
ITEM_G_GENERAL = "General partner or LLC member-manager"
ITEM_G_LIMITED = "Limited partner or other LLC member"

# Single glyphs tax software prints inside (or instead of) a checkbox.
MARK_TEXTS = frozenset({"X", "x", "✓", "✔", "✗", "✘", "☑", "☒", "■", "●"})

_ITEM_G_REGION_WIDTH = 30.0   # how far left of the option text a box/mark may sit
_ITEM_G_ROW_TOLERANCE = 6.0   # max vertical offset between box centre and text row


def _vcenter(obj: dict) -> float:
    return obj.get("doctop", obj["top"]) + (obj["bottom"] - obj["top"]) / 2


def _hcenter(obj: dict) -> float:
    return (obj["x0"] + obj["x1"]) / 2


def _is_mark_word(word: dict) -> bool:
    return word.get("text", "").strip() in MARK_TEXTS


def _inside(obj: dict, box: dict, pad: float = 2.0) -> bool:
    bx_top = box.get("doctop", box["top"])
    bx_bottom = bx_top + (box["bottom"] - box["top"])
    return (box["x0"] - pad <= _hcenter(obj) <= box["x1"] + pad
            and bx_top - pad <= _vcenter(obj) <= bx_bottom + pad)


def is_same_spot(a: dict, b: dict) -> bool:
    """Is a in the middle of b, such as a word and the single letter it consists of?"""
    return _inside(a, b, pad=0.5) and abs(a["x0"] - b["x0"]) < 1


def _option_state(option_x0: float, row_center: float, boxes: list, marks: list) -> tuple:
    """Return (has_box, checked) for one Item G option whose text starts at option_x0."""
    def in_region(obj):
        return (obj["x0"] >= option_x0 - _ITEM_G_REGION_WIDTH
                and obj["x1"] <= option_x0 + 1.0
                and abs(_vcenter(obj) - row_center) <= _ITEM_G_ROW_TOLERANCE)

    region_boxes = [b for b in boxes if in_region(b)]
    if region_boxes:
        checked = (
            any(b.get("checked") is True for b in region_boxes)
            or any(_inside(m, b) for m in marks for b in region_boxes)
        )
        return True, checked
    # No box graphics at all (flattened text-only output): a standalone mark
    # (its own word, or a dingbat glyph) just left of the option text is the
    # answer. Characters that are part of longer words never count here.
    return False, any(
        in_region(m) for m in marks
        if m.get("source") != "glyph" or m.get("standalone")
    )


def without_unclear(boxes: list, marks: list) -> tuple:
    """(the clear marks, the boxes that have only unclear ink on them)."""
    clear = [m for m in marks if not m.get("unclear")]
    return clear, [b for b in boxes if not b.get("checked") and not any(_inside(m, b) for m in clear)
                   and any(m.get("unclear") and _inside(m, b, pad=0) for m in marks)]


def option_mark(option_x0: float, row_center: float, boxes: list, marks: list) -> dict | None:
    """The ticked box (or the mark, when no box is drawn) left of an option's text."""
    near = [o for o in [*boxes, *marks]
            if o["x0"] >= option_x0 - _ITEM_G_REGION_WIDTH and o["x1"] <= option_x0 + 1.0
            and abs(_vcenter(o) - row_center) <= _ITEM_G_ROW_TOLERANCE]
    return near[0] if near else None


def read_item_g(words: list, checkboxes: dict | None = None) -> dict | None:
    """Read the 2025 Item G checkbox pair.

    words:      pdfplumber word dicts for one partner's page group.
    checkboxes: {"boxes": [...], "marks": [...]} from
                extractor.checkboxes.collect_checkboxes. Each box is a bbox dict
                with "checked": True / False / None (None = drawn box, state
                unknown, decided by marks inside it). Marks are bbox dicts of
                check glyphs or strokes; a "glyph" mark only counts outside a
                box when it is "standalone" (a dingbat check character).

    Returns None when there is no Item G checkbox row (older layouts), so the
    caller can fall back to the legacy label. Otherwise returns
    {"value": str, "status": "checked" | "none" | "both" | "unreadable",
     "label_bbox": dict, "mark": dict of the ticked box (only when "checked")}.
    """
    checkboxes = checkboxes or {}
    boxes = list(checkboxes.get("boxes", []))
    # Mark glyphs often land in the word stream between "G" and "General";
    # drop them before matching the label, and treat them as marks.
    mark_words = [w for w in words if _is_mark_word(w)]
    plain = [w for w in words if not _is_mark_word(w)]
    marks, unclear_boxes = without_unclear(boxes, list(checkboxes.get("marks", [])) + mark_words)

    g_bbox = find_label_position(plain, ITEM_G_LABEL)
    if g_bbox is None:
        return None

    unreadable = {"value": "", "status": "unreadable", "label_bbox": g_bbox}
    row_center = _vcenter(g_bbox)
    limited_bbox = find_label_position(plain, ITEM_G_LIMITED_LABEL)
    if (limited_bbox is None
            or abs(_vcenter(limited_bbox) - row_center) > _ITEM_G_ROW_TOLERANCE
            or limited_bbox["x0"] < g_bbox["x1"]):
        return unreadable

    general_x0 = g_bbox["words"][1]["x0"]   # where the "General ..." option text starts
    if option_mark(general_x0, row_center, unclear_boxes, []) or option_mark(
            limited_bbox["x0"], _vcenter(limited_bbox), unclear_boxes, []):
        return unreadable
    general_has_box, general_checked = _option_state(general_x0, row_center, boxes, marks)
    limited_has_box, limited_checked = _option_state(
        limited_bbox["x0"], _vcenter(limited_bbox), boxes, marks)

    if general_checked and limited_checked:
        return {"value": "", "status": "both", "label_bbox": g_bbox}
    if general_checked:
        return {"value": ITEM_G_GENERAL, "status": "checked", "label_bbox": g_bbox,
                "mark": option_mark(general_x0, row_center, boxes, marks)}
    if limited_checked:
        return {"value": ITEM_G_LIMITED, "status": "checked", "label_bbox": g_bbox,
                "mark": option_mark(limited_bbox["x0"], _vcenter(limited_bbox), boxes, marks)}
    if general_has_box and limited_has_box:
        return {"value": "", "status": "none", "label_bbox": g_bbox}
    return unreadable


def find_all_label_positions(words: list, label: str) -> list:
    """Every place the label's tokens appear consecutively, in reading order."""
    found = []
    start = 0
    while start < len(words):
        bbox = find_label_position(words[start:], label)
        if bbox is None:
            break
        found.append(bbox)
        start = next(i for i, w in enumerate(words) if w is bbox["words"][0]) + 1
    return found


def _box_number_before(words: list, bbox: dict) -> dict | None:
    """The box-number token ("15", "9a") just left of the label on its line, if any."""
    first = bbox["words"][0]
    return next((
        w for w in words
        if _BOX_NUMBER_TOKEN_RE.match(w["text"])
        and 0 <= first["x0"] - w["x1"] <= 25
        and abs(w["top"] - first["top"]) < 3
    ), None)


def _follows_box_number(words: list, bbox: dict) -> bool:
    return _box_number_before(words, bbox) is not None


def find_field_label(words: list, field_def: dict) -> dict | None:
    """find_label_position on a FIELD_MAP entry's label, then its legacy_labels.

    When a label's text appears more than once (on the 2025 form "Credits" is
    also in the Part III title), the occurrence printed right after a box
    number wins; otherwise the first one in reading order."""
    for label in [field_def["label"], *field_def.get("legacy_labels", [])]:
        matches = find_all_label_positions(words, label)
        if matches:
            numbered = [m for m in matches if _follows_box_number(words, m)]
            return (numbered or matches)[0]
    return None


# ---------------------------------------------------------------------------
# Amount placement (Part III, capital account, liabilities).
#
# On the 2025 IRS form each amount is printed in a field box just BELOW its
# label, and Part III has two columns. Each amount word is given to exactly
# one label: the label on the same line to its left, or else the nearest label
# just above it, and only labels in its own column count. A box that ends up
# with two different amounts is left blank and flagged, never guessed.
# ---------------------------------------------------------------------------

# Dollar amounts as printed: 250, 12000, 1,234, 1,234.56, (1,234), -250, $1,234, 0.
AMOUNT_RE = re.compile(r"^\(?-?\$?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?|\.\d{1,2})\)?$")
# Box numbers printed next to labels on the K-1 (boxes 1-23, e.g. "9a", "21").
_BOX_NUMBER_TOKEN_RE = re.compile(r"^(?:[1-9]|1[0-9]|2[0-3])[a-c]?$", re.IGNORECASE)

_SAME_LINE_TOLERANCE = 4.0   # value centre within this of the label centre = same line
_BELOW_MAX = 20.0            # value box centre at most this far below its label centre
_BOX_NUMBER_GAP = 25.0       # box number to its label; boxes 22-23 have a checkbox between
_FOOTER_HEIGHT = 30.0        # a page number is at most this far above the last printed row
_CODE_LINE_MAX_GAP = 30.0    # lines of a multi-code box are at most this far apart


def is_amount_word(text: str) -> bool:
    text = text.strip()
    if not AMOUNT_RE.match(text):
        return False
    return text.startswith("(") == text.endswith(")")


# A number in a shape that isn't clearly one amount: "1,234-", "<1,234>", "1.234,00",
# "(1,234", "1,234CR", "Z1,234". Never read as a value, always reported.
_ODD_NUMBER_RE = re.compile(
    r"^[(<\[$+=~\-\u2010-\u2015\u2212*#]*\.?\d[\d,.]*[)>\]*#+\-\u2010-\u2015\u2212]*(?:CR|DR)?$", re.IGNORECASE)
_THOUSANDS_RE = re.compile(r"\d,\d{3}")


def is_number_word(text: str) -> bool:
    """An amount, or anything else that looks like a number someone should see."""
    text = text.strip()
    if not is_amount_word(text):
        text = text.replace(" ", "")      # "- 500", see join_split_parentheses
    return is_amount_word(text) or bool(_ODD_NUMBER_RE.match(text) or _THOUSANDS_RE.search(text))


# Words that say the amount is on another page: "See Stmt 24".
_REFERENCE_WORDS = frozenset({
    "stmt", "stmts", "statement", "statements", "attached", "attachment", "attachments", "various", "footnote",
    "footnotes", "ref", "reference"})
_BEFORE_A_REFERENCE_NUMBER = _REFERENCE_WORDS | {
    "see", "st", "sch", "schedule", "note", "notes", "exhibit", "page", "pg", "no", "line", "form", "#"}


def _plain(word: dict) -> str:
    return word["text"].lower().strip("*.,:;()")


def is_reference_word(word: dict) -> bool:
    return re.sub(r"[#\d]+$", "", _plain(word)) in _REFERENCE_WORDS      # also "Stmt24"


def form_text_ids(printed_words: list) -> set:
    """id(word) of the form's own sentences about statements, which are not answers."""
    return {id(w) for phrase in ("See attached statement for additional information",
                                 "*See attached statement for additional information", "attach statement",
                                 "See separate instructions", "See instructions")
            for bbox in find_all_label_positions(printed_words, phrase) for w in bbox["words"]}


def reference_text(printed_words: list, word: dict, label_ids) -> str:
    """The words around a reference word on its line: "See Stmt 24"."""
    line = sorted((v for v in printed_words if id(v) not in label_ids and abs(_doctop(v) - _doctop(word)) < 3),
                  key=lambda v: v["x0"])
    at = next(i for i, v in enumerate(line) if v is word)
    first = last = at
    while first and line[first]["x0"] - line[first - 1]["x1"] <= _WORD_SPACE:
        first -= 1
    while last + 1 < len(line) and line[last + 1]["x0"] - line[last]["x1"] <= _WORD_SPACE:
        last += 1
    return " ".join(v["text"] for v in line[first:last + 1])


_STATEMENT_NUMBER_RE = re.compile(r"^(?:[-\u2013] ?)?#?\d+[A-Za-z]?[.,;]*(?: ?[-\u2013])?$")
_LIST_WORDS = frozenset({"&", "and", ",", "-", "to", "thru", "through", "or", "/", "+"})
_BOX_WIDTH = 150.0       # a box's amount is at most this far right of its text


def reference_number_ids(printed_words: list, label_ids) -> set:
    """id(word) of numbers that name a statement: "See Stmt 24", "Stmts 3, 24 & 26",
    "24 STMT", or a bare number under "See Statement" in the same box."""
    def names_a_statement(w, line):
        """Going left from w over other numbers and "and": is there a reference word?"""
        x, first = w["x0"], True
        for v in sorted((v for v in line if v["x1"] <= w["x0"] + 1), key=lambda v: -v["x1"]):
            if id(v) in label_ids:
                return False
            if _plain(v) in _BEFORE_A_REFERENCE_NUMBER or v["text"] == "#" or is_reference_word(v):
                return bare or first and x - v["x1"] <= _WORD_SPACE
            if not bare or not (v["text"].lower() in _LIST_WORDS or _STATEMENT_NUMBER_RE.match(v["text"])):
                return False
            x, first = v["x0"], False
        return False

    found = set()
    others = [w for w in printed_words if id(w) not in label_ids]
    for w in others:
        bare = _STATEMENT_NUMBER_RE.match(w["text"]) is not None
        if not bare and not is_number_word(w["text"]):
            continue
        line = [v for v in printed_words if v is not w and abs(_doctop(v) - _doctop(w)) < 3]
        after = min((v for v in line if v["x0"] >= w["x1"] - 1), key=lambda v: v["x0"], default=None)
        if names_a_statement(w, line):
            found.add(id(w))
        elif not bare:
            continue
        elif (after is not None and id(after) not in label_ids and is_reference_word(after)
              and after["x0"] - w["x1"] <= _MAX_WORD_GAP):
            found.add(id(w))
        elif any(is_reference_word(v) and 3 <= _doctop(w) - _doctop(v) <= 15
                 and v["x0"] - 60 <= w["x0"] <= v["x0"] + _BOX_WIDTH for v in others) and not any(
                (abs(v["x0"] - w["x1"]) <= _MAX_WORD_GAP or abs(w["x0"] - v["x1"]) <= _MAX_WORD_GAP)
                and not _STATEMENT_NUMBER_RE.match(v["text"]) for v in line):
            found.add(id(w))
    return found


def join_split_parentheses(words: list) -> list:
    """"( 1,234 )" printed as three words becomes one, so the minus sign isn't lost.
    A lone "(", ")" or "-" touching an amount makes it an unusual number instead."""
    result, dropped = list(words), set()
    for i, w in enumerate(words):
        if "form_field" in w or not is_amount_word(w["text"]) or w["text"].startswith("("):
            continue
        line = [v for v in words if v is not w and "form_field" not in v and abs(_doctop(v) - _doctop(w)) < 3]
        before = max((v for v in line if v["x1"] <= w["x0"] + 1), key=lambda v: v["x1"], default=None)
        after = min((v for v in line if v["x0"] >= w["x1"] - 1), key=lambda v: v["x0"], default=None)
        opens = before is not None and before["text"] == "(" and w["x0"] - before["x1"] <= _MAX_WORD_GAP
        closes = after is not None and after["text"] == ")" and after["x0"] - w["x1"] <= _MAX_WORD_GAP
        minus = "-\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
        if opens and closes:
            pieces, text = [before, after], f"({w['text']})"
        elif opens:
            pieces, text = [before], f"({w['text']}"
        elif before is not None and before["text"] in tuple(minus) and w["x0"] - before["x1"] <= _WORD_SPACE:
            pieces, text = [before], f"{before['text']} {w['text']}"
        elif after is not None and after["text"] in tuple(minus) and after["x0"] - w["x1"] <= _WORD_SPACE:
            pieces, text = [after], f"{w['text']} {after['text']}"
        else:
            continue
        dropped |= {id(p) for p in pieces}
        result[i] = {**w, "text": text, "x0": min(w["x0"], *(p["x0"] for p in pieces)),
                     "x1": max(w["x1"], *(p["x1"] for p in pieces))}
    return [w for w in result if id(w) not in dropped]


def form_line_amount(texts: list) -> str:
    """The amount typed on one form-field line, or "" when it isn't exactly one.

    A form field holds only its value, so a bare "20" is $20 here, never a box
    number. Loose symbols are rejoined ("$ 1,234"); two numbers never are."""
    text = "".join(texts)
    if sum(any(c.isdigit() for c in t) for t in texts) != 1:
        return ""
    ok = AMOUNT_RE.match(text) and text.startswith("(") == text.endswith(")")
    return text if ok else ""


def _doctop(obj: dict) -> float:
    return obj.get("doctop", obj["top"])


def _mid(obj: dict) -> float:
    return obj.get("doctop", obj["top"]) + (obj["bottom"] - obj["top"]) / 2


def _is_small_number(text: str) -> bool:
    """A bare 1-23: a dollar amount or a box number, depending on where it is."""
    return bool(_BOX_NUMBER_TOKEN_RE.match(text)) and text.isdigit()


def _has_letter(text: str) -> bool:
    return any(c.isalpha() for c in text)


def _column_starts(words: list, label_bboxes: dict) -> list:
    """x where each numbered box starts: its printed number, else its label."""
    starts = []
    for key, bb in label_bboxes.items():
        if bb is not None and key.startswith("box_"):
            starts.append((_box_number_before(words, bb) or bb)["x0"])
    return starts


def box_number_tokens(words: list, label_bboxes: dict) -> list:
    """Numbers that belong to the text right after them: a box number before its
    label ("14 Self-employment"), or a percentage ("20 %").

    A number in one column followed by a code in the next is not one of these:
    Box 1's "12" can sit just left of Box 14's code "A"."""
    starts = _column_starts(words, label_bboxes)

    def belongs_to(v, w):
        return (0 < v["x0"] - w["x1"] <= _BOX_NUMBER_GAP and abs(_doctop(v) - _doctop(w)) < 3
                and (_has_letter(v["text"]) or v["text"] == "%")
                and not any(w["x1"] <= x <= v["x1"] for x in starts))

    return [
        w for w in words
        if _BOX_NUMBER_TOKEN_RE.match(w["text"])
        and any(belongs_to(v, w) for v in words if v is not w)
    ]


# First label word after each box number. Boxes 22-23 have no field in this app.
_BOX_LABEL_STARTS = {
    **{key.removeprefix("box_"): field_def["label"].split()[0].lower()
       for key, field_def in FIELD_MAP.items() if key.startswith("box_")},
    "22": "more", "23": "more",
}


def not_amount_numbers(words: list, box_numbers: list) -> list:
    """Those box_number_tokens that certainly aren't amounts: a box number before
    that box's own label, or a percentage. In "5 STMT" the 5 is not one."""
    return [
        w for w in box_numbers
        if any(0 < v["x0"] - w["x1"] <= _BOX_NUMBER_GAP and abs(_doctop(v) - _doctop(w)) < 3
               and v["text"].lower() in ("%", _BOX_LABEL_STARTS.get(w["text"].lower()))
               for v in words)
    ]


def _is_page_number(word: dict, printed_words: list) -> bool:
    """A bare number alone on the lowest printed row of its page."""
    page_start = _doctop(word) - word["top"]
    return _is_small_number(word["text"]) and not any(
        w is not word and abs(_doctop(w) - w["top"] - page_start) < 1
        and w["top"] > word["top"] - 3
        for w in printed_words)


def doubtful_small_numbers(amount_words: list, printed_words: list, label_bbox: dict,
                           right_limit: float, own_number: str, label_ids,
                           reference_ids=frozenset()) -> list:
    """Those of a box's placed words that may be a box or statement number after all.

    reference_ids: see reference_number_ids; those are always doubtful.

    A bare 1-23 is doubtful when:
    - text follows it further along the same line;
    - text that isn't a label comes right before it ("See Statement 3");
    - it equals the box's own number and the form doesn't print that number in
      its usual place left of the label;
    - it may be the page number.
    label_ids: id(word) of the form's own labels and box numbers."""
    own_number_seen = _box_number_before(printed_words, label_bbox) is not None

    def follows_text(w):
        return any(label_bbox["x0"] - 15 <= v["x0"]
                   and 0 <= w["x0"] - v["x1"] <= _MAX_WORD_GAP
                   and abs(_doctop(v) - _doctop(w)) < 3 and _has_letter(v["text"])
                   and id(v) not in label_ids
                   for v in printed_words)

    return [
        w for w in amount_words
        if id(w) in reference_ids or "form_field" not in w and _is_small_number(w["text"]) and (
            (w["text"] == own_number and not own_number_seen)
            or _is_page_number(w, printed_words)
            or follows_text(w)
            or any(v["x0"] > w["x1"] and v["x1"] <= right_limit + 1
                   and abs(_doctop(v) - _doctop(w)) < 3 and _has_letter(v["text"])
                   for v in printed_words))
    ]


def in_column(word: dict, left: float, right: float) -> bool:
    """True when the word sits between a column's left edge and the next column.

    A word typed into a form field goes by the middle of its field box: the
    right column's narrow code boxes start just left of its box numbers."""
    if "form_rect" in word:
        return word["x0"] >= left and (word["form_rect"][0] + word["form_rect"][2]) / 2 < right
    return word["x0"] >= left and word["x1"] <= right + 1


def column_right_limits(words: list, label_bboxes: dict) -> dict:
    """For each found label, the x where the next Part III column to its right starts.

    Only the numbered boxes start a column: the box_* labels and the box number
    printed just left of each one (the "14" before "Self-employment ..."). Other
    labels and stray numbers (an Item J "20 %") share the left half of the form
    with the capital account and liabilities and must not cut those off.
    No column to the right gives float("inf")."""
    starts = []
    for key, bb in label_bboxes.items():
        if bb is None or not key.startswith("box_"):
            continue
        starts.append(bb["x0"])
        number = _box_number_before(words, bb)
        if number is not None:
            starts.append(number["x0"])
    limits = {}
    for key, bb in label_bboxes.items():
        if bb is None:
            continue
        right = [x for x in starts if x > bb["x1"] + 1]
        limits[key] = min(right) if right else float("inf")
    return limits


_LIABILITY_HEADER_MAX = 70.0   # Item K1's last row sits ~50pt below its column headers


def _center_x(word: dict) -> float:
    x0, x1 = ((word["form_rect"][0], word["form_rect"][2]) if "form_rect" in word
              else (word["x0"], word["x1"]))
    return (x0 + x1) / 2


def beginning_ending_split(printed_words: list, label_bbox: dict) -> float | None:
    """x between the "Beginning" and "Ending" columns of a liability row.

    Item K1 has a "Beginning ... Ending" header row above the liabilities. The
    columns split halfway between the two headers. Layouts without that header
    have a single amount per liability: None."""
    label_mid = _mid(label_bbox)
    headers = [
        (_mid(b), (b["x1"] + e["x0"]) / 2)
        for b in printed_words if b["text"].lower() == "beginning"
        for e in printed_words if e["text"].lower() == "ending"
        and e["x0"] > b["x1"] and abs(_mid(e) - _mid(b)) < 3
        and 0 < label_mid - _mid(b) <= _LIABILITY_HEADER_MAX
    ]
    return max(headers)[1] if headers else None


def split_columns(words: list, split: float) -> tuple:
    """(beginning, ending, words printed across the line between them)."""
    across = [w for w in words if "form_rect" not in w and w["x0"] < split < w["x1"]]
    rest = [w for w in words if w not in across]
    return [w for w in rest if _center_x(w) < split], [w for w in rest if _center_x(w) >= split], across


# Capital account and liability rows (Items L and K1) are only about 12pt apart
# on the 2025 form, and each value sits on its label's own line: in a field box
# that runs from the row above down to a rule just under the label. So these
# rows never use the "below" rule. A value belongs to the row whose label line
# it is on, from _ROW_ABOVE above that line to _SAME_LINE_TOLERANCE below it.
_ROW_PREFIXES = ("capital_", "liability_", "item_n_")
_ROW_ABOVE = 8.0
_ITEM_N_ABOVE = 5.0      # its rows are only 12pt apart and its labels one line: nearer is surer


def _row_mid(label_bbox: dict) -> float:
    """Middle of a row label's last line, where its value is printed.

    "Qualified nonrecourse financing" takes two lines; its amount and its $
    sit on the second one."""
    words = label_bbox.get("words") or [label_bbox]
    last = max(_doctop(w) for w in words)
    line = [w for w in words if _doctop(w) > last - 3]
    return sum(_mid(w) for w in line) / len(line)


def place_amounts(words: list, label_bboxes: dict, exclude_word_ids=frozenset(),
                  limits: dict | None = None, accepts=None) -> tuple:
    """Give every amount word to at most one label.

    Returns ({field_key: [words]}, {field_key: [unclear words]}).

    Capital account and liability labels take only amounts on their own row
    (see _ROW_ABOVE). An amount within _BELOW_MAX of such a row that is on no
    row's line, or on the line of two rows at once, is unclear: it is listed
    under the nearest row(s) so the caller can leave them blank with a warning.

    Other labels: the label on the same line to the word's left (closest one),
    else the nearest label above it within _BELOW_MAX, counting only labels
    whose column holds the word. Words that fit no label are left unplaced.
    Words typed into a form field are placed whatever they say, so the caller
    can flag text that isn't an amount. Box numbers must be in
    exclude_word_ids: a bare 1-23 inside a label's area otherwise counts as an
    amount. accepts: which printed words to place; by default every number, also
    those in a shape that can't be read, so that the caller can report them."""
    accepts = accepts or (lambda w: is_number_word(w["text"]))
    labels = {k: bb for k, bb in label_bboxes.items() if bb is not None}
    limits = limits if limits is not None else column_right_limits(words, labels)
    rows = {k: _row_mid(bb) for k, bb in labels.items() if k.startswith(_ROW_PREFIXES)}
    owners: dict = {}
    unclear: dict = {}
    for w in words:
        if id(w) in exclude_word_ids:
            continue
        if "form_field" not in w and not accepts(w):
            continue
        w_mid = _mid(w)
        same_line, above, on_row, near_row = [], [], [], []
        for key, bb in labels.items():
            if not in_column(w, bb["x0"] - 2, limits[key]):
                continue
            if key in rows:
                d = w_mid - rows[key]
                row_above = _ITEM_N_ABOVE if key.startswith("item_n_") else _ROW_ABOVE
                if -row_above <= d <= _SAME_LINE_TOLERANCE and w["x0"] >= bb["x1"] - 1:
                    on_row.append(key)
                elif abs(d) <= _BELOW_MAX:
                    near_row.append((abs(d), key))
                continue
            d = w_mid - _mid(bb)
            if abs(d) <= _SAME_LINE_TOLERANCE and w["x0"] >= bb["x1"] - 1:
                same_line.append((bb["x1"], key))
            elif _SAME_LINE_TOLERANCE < d <= _BELOW_MAX:
                above.append((_mid(bb), key))
        if len(on_row) == 1:
            owners.setdefault(on_row[0], []).append(w)
        elif on_row:
            for key in on_row:
                unclear.setdefault(key, []).append(w)
        elif same_line:
            owners.setdefault(max(same_line)[1], []).append(w)
        elif above:
            owners.setdefault(max(above)[1], []).append(w)
        elif near_row:
            nearest = min(near_row)[0]
            for dist, key in near_row:
                if dist - nearest < 0.5:
                    unclear.setdefault(key, []).append(w)
    return owners, unclear


def _amounts_without_code(line: str) -> list:
    """Amounts on a line that has no code. A bare 1-23 counts only at the start of
    the line, so "Page 1 of 2" is not one but "5 STMT" is."""
    return [t for i, t in enumerate(line.split())
            if is_number_word(t) and not (i and _is_small_number(t) and _has_letter(line))]


def drop_page_numbers(section_words: list, label_bbox: dict, printed_words: list) -> list:
    """Remove bare small numbers that stand alone at the foot of a page, well
    below the rest of a multi-code section. A section with no box after it runs
    to the end of the pages, page numbers included."""
    def at_page_foot(word):
        page_start = _doctop(word) - word["top"]
        lowest = max(w["top"] for w in printed_words
                     if abs(_doctop(w) - w["top"] - page_start) < 1)
        return word["top"] >= lowest - _FOOTER_HEIGHT

    kept, last = [], _mid(label_bbox)
    for w in sorted(section_words, key=_mid):
        alone = not any(v is not w and abs(_mid(v) - _mid(w)) < 4 for v in section_words)
        if (alone and _is_small_number(w["text"]) and _mid(w) - last > _CODE_LINE_MAX_GAP
                and at_page_foot(w)):
            continue
        kept.append(w)
        last = _mid(w)
    return kept


def _code_line_amount(value: str, rest: str) -> bool:
    """Is what follows the code one clear amount? Not when it is two numbers, or a
    bare number with text behind it ("5 STMT")."""
    numbers = [t for t in value.split() if any(c.isdigit() for c in t)]
    if len(numbers) != 1:
        return False
    # "500-" is how some software prints a negative; it is shown as printed.
    if not form_line_amount(re.sub(r"(?<=\d)-$", "", value).split()):
        return False
    if rest and value and not value[-1].isspace():
        return False      # something is stuck to the number: "1,234*", "1,234CR"
    # Another number, code or statement reference behind it must not be lost.
    words = rest.split()
    if any(any(c.isdigit() for c in t) or _CODE_RE.match(t) or is_reference_word({"text": t}) for t in words):
        return False
    return not words or not numbers[0].isdigit()


_CODE_RE = re.compile(r"^[A-Z]{1,2}\*?$")
_GLUED_CODE_RE = re.compile(r"^[A-Z]{1,2}\*?\$?\d{3,}(?:\.\d\d)?$")      # "A5000"
_ROW_TOLERANCE = 3.5     # words whose tops differ less are on one printed row


def _rows(words: list) -> list:
    """The words' printed rows, each from left to right."""
    rows = []
    for w in sorted(words, key=_doctop):
        if rows and _doctop(w) - _doctop(rows[-1][0]) < _ROW_TOLERANCE:
            rows[-1].append(w)
        else:
            rows.append([w])
    return [sorted(row, key=lambda w: w["x0"]) for row in rows]


def _code_lines(section_words: list) -> list:
    """The lines of a multi-code box, as lists of words. An amount printed slightly
    above or below its code belongs to it, but only while there is one code and one
    amount: rows printed close together are split again."""
    lines, chain = [], []
    for w in sorted(section_words, key=lambda w: (round(w["top"]), w["x0"])) + [None]:
        if w is not None and (not chain or abs(w["top"] - chain[-1]["top"]) < 8):
            chain.append(w)
            continue
        if sum(is_number_word(v["text"]) for v in chain) > 1 or sum(
                bool(_CODE_RE.match(v["text"])) for v in chain) > 1:
            lines += _rows(chain)
        elif chain:
            lines.append(chain)
        chain = [w]
    return lines


_FOOTER_TOP = 740.0      # only the last half inch or so of a letter page is a footer


def _without_form_numbers(line: list) -> list:
    """A line of a multi-code box without the numbers that aren't amounts: all of
    them in a footer such as "Drake Software 2024", and "1231" in "Section 1231 gain"."""
    if "form_field" in line[0] or not _has_letter(line[0]["text"]) or _CODE_RE.match(line[0]["text"]):
        return line
    numbers = [w for w in line if is_number_word(w["text"])]
    if numbers and line[0]["top"] >= _FOOTER_TOP and all(_is_form_text_number(w, line) for w in numbers):
        return []
    return [w for i, w in enumerate(line) if not (
        i and re.fullmatch(r"\d{3,4}[.,:]?", w["text"]) and _plain(line[i - 1]) in ("section", "sec", "form")
        and w["x0"] - line[i - 1]["x1"] <= _WORD_SPACE)]


def _is_code_reference(line: str) -> bool:
    """"Z STMT", "Z* See attached", or "STMT" alone: the amount is somewhere else."""
    words = [{"text": t} for t in line.split()]
    if words and _CODE_RE.match(words[0]["text"]) and len(words) > 1:
        words = words[1:]
    return bool(words) and (is_reference_word(words[0]) or (
        _plain(words[0]) == "see" and any(is_reference_word(w) for w in words[1:])))


def extract_multi_code_section(section_words: list, unread: list | None = None,
                               places: list | None = None) -> tuple:
    """Like extract_multi_code_pairs, but also returns amounts found on a line
    with no code letter (so they can be flagged instead of silently lost).

    unread: a list that receives the printed lines that have a code or a statement
    reference but not one clear amount.
    places: a list that receives each pair's words (the code and its amount)."""
    pairs, orphans, unclear, lone_codes, pair_words = [], [], [], [], []
    lines = [words for words in map(_without_form_numbers, _code_lines(section_words)) if words]
    texts = [" ".join(w["text"] for w in words).strip() for words in lines]
    for words, line in zip(lines, texts):
        match = _MULTI_CODE_RE.match(line)
        if match and _code_line_amount(match.group(2), line[match.end():]):
            pairs.append({"code": match.group(1), "value": match.group(2).strip()})
            pair_words.append(words[:1 + len(match.group(2).split())])
        elif match and any(c.isdigit() for c in match.group(2)) or _is_code_reference(line) or (
                _CODE_RE.match(line.split()[0]) and _amounts_without_code(line)) or any(
                _GLUED_CODE_RE.match(t) for t in line.split()):
            unclear.append(line)
        elif _CODE_RE.match(line):
            lone_codes.append(line)
        else:
            orphans.extend(_amounts_without_code(line))
    # A code without an amount or an amount without a code can mean that the amounts
    # are printed a line higher or lower than their codes. Then no pair is certain.
    if pairs and (lone_codes or orphans):
        unclear = [t for t in texts if any(c.isdigit() for c in t) or t in lone_codes or t in unclear]
        pairs, orphans, pair_words = [], [], []
    if unread is not None:
        unread.extend(unclear)
    if places is not None:
        places.extend(pair_words)
    return pairs, orphans


# ---------------------------------------------------------------------------
# Numbers that ended up in no box. Every one is reported with its place on the
# form, so that a blank box never hides an amount.
# ---------------------------------------------------------------------------

_FORM_NUMBER_BEFORE = frozenset({
    "form", "section", "sections", "sec", "§", "cat", "schedule", "rev", "version", "omb"})
# Words that come before a number that isn't money, such as a software's own footer.
_NOT_MONEY_RE = re.compile(
    r"^(?:client|partner|investor|account|acct|id|copy|k-1|ver|version|v|v?\d+(?:\.\d+)+)[.:#]*$", re.IGNORECASE)
_NEAR_BOX = 60.0      # a number this far below a box's label is reported with that box


def _is_form_text_number(word: dict, printed_words: list) -> bool:
    """A number in a sentence of the form or in a footer: "Form 1065", "Page 1 of 2",
    "Drake Software 2024", "28 %"."""
    line = [v for v in printed_words if v is not word and abs(_doctop(v) - _doctop(word)) < 3]
    before = [v for v in line if -1 <= word["x0"] - v["x1"] <= _WORD_SPACE]
    after = [v for v in line if -1 <= v["x0"] - word["x1"] <= _WORD_SPACE]
    if any(v["text"] == "%" for v in line if -1 <= v["x0"] - word["x1"] <= 12):
        return True
    # An amount can follow such words too: "UBIA of 1,500,000", "Total of 5000".
    if re.fullmatch(r"\d{1,3}[).,]*", word["text"]) and any(
            _plain(v) == "page" or _plain(v) == "of" and any(
                re.fullmatch(r"#?\d{1,3}", u["text"]) and -1 <= v["x0"] - u["x1"] <= _WORD_SPACE for u in line)
            for v in before):
        return True
    if re.fullmatch(r"\d{1,4}[).,]*", word["text"]) and any(_plain(v) in _FORM_NUMBER_BEFORE for v in before):
        return True
    if re.fullmatch(r"20[1-3]\d[.,]?", word["text"]):
        return any(_has_letter(v["text"]) or v["text"].endswith(")") for v in before + after)
    return _is_page_number(word, printed_words)


def stray_numbers(printed_words: list, claimed_ids: set, label_bboxes: dict, limits: dict,
                  box_numbers: list) -> list:
    """Printed numbers in Part III and Items K to N that no box has read or flagged,
    as (text, field_key or None, place). field_key is the box just above, if near."""
    boxes = {k: bb for k, bb in label_bboxes.items() if k.startswith("box_")}
    rows = {k: bb for k, bb in label_bboxes.items() if k.startswith(_ROW_PREFIXES)}
    part3_left = min((bb["x0"] for bb in boxes.values()), default=float("inf")) - _BOX_NUMBER_GAP
    part3_top = min((_doctop(bb) for bb in boxes.values()), default=float("inf")) - 15
    money_top = min((_doctop(bb) for bb in rows.values()), default=float("inf")) - 45
    # Below the form's own last line there is only what the software prints there.
    form_end = min((_doctop(bb) - 3 for bb in find_all_label_positions(
        printed_words, "For Paperwork Reduction Act Notice")), default=float("inf"))
    known_numbers = {id(n) for bb in boxes.values()
                     if (n := _box_number_before(printed_words, bb)) is not None}

    # Headings a number can be under: (middle, left, right limit, field key, description).
    headings = [(_mid(bb), bb["x0"] - _BOX_NUMBER_GAP - 5, limits[k], k, "") for k, bb in label_bboxes.items()
                if k in boxes or k in rows]
    for n in box_numbers:
        if id(n) in known_numbers:
            continue
        text = sorted((v for v in printed_words if v["x0"] >= n["x0"] and abs(_doctop(v) - _doctop(n)) < 3),
                      key=lambda v: v["x0"])
        right = min((bb["x0"] - _BOX_NUMBER_GAP for bb in boxes.values() if bb["x0"] > n["x1"] + 30),
                    default=float("inf"))
        words = [v["text"] for v in text if v["x0"] < right][:5]
        headings.append((_mid(n), n["x0"] - 5, right, None, f'under "{" ".join(words)}"'))
    for bbox in find_all_label_positions(printed_words, "Net Unrecognized Section 704(c)"):
        headings.append((_mid(bbox), 0.0, part3_left, None, "in Item N"))

    found = []
    for w in printed_words:
        if id(w) in claimed_ids or not is_number_word(w["text"]):
            continue
        if _doctop(w) >= form_end > money_top:
            continue
        middle = _center_x(w)
        in_part3 = middle >= part3_left and _doctop(w) >= part3_top
        if not in_part3 and _doctop(w) < money_top or _is_form_text_number(w, printed_words):
            continue
        labelled = re.fullmatch(r"#?\d+(?:\.\d)?", w["text"]) and (w["text"][0] == "#" or any(
            _NOT_MONEY_RE.match(v["text"]) and -1 <= w["x0"] - v["x1"] <= _WORD_SPACE
            and abs(_doctop(v) - _doctop(w)) < 3 for v in printed_words))
        above = [h for h in headings if h[0] <= _mid(w) + _SAME_LINE_TOLERANCE and h[1] <= middle < h[2]]
        if not above:
            found.append((w["text"], None, "in Part III" if in_part3 else "in the lower left of the form"))
            continue
        mid, _, _, key, place = max(above, key=lambda h: h[0])
        near = _mid(w) - mid <= _NEAR_BOX
        if labelled and not near:
            continue      # "Client 10234", "K-1 #12"
        found.append((w["text"], key if near else None, place or f"below {_box_name(key)}"))
    return found


def _box_name(key: str) -> str:
    if key.startswith("box_"):
        return f"Box {key.removeprefix('box_')}"
    return f"\"{FIELD_MAP[key]['label']}\""


def unclaimed_form_amounts(all_words: list, claimed_ids: set, label_bboxes: dict,
                           known_texts: set) -> list:
    """Amounts typed into form fields that no box has read or flagged.

    Dollar amounts live in Part III and, on the left half of the form, from the
    liabilities down. Fields above those hold names, ID numbers, the tax year
    and Item J percentages, so a bare number there is not an amount; one with a
    thousands comma or parentheses is reported wherever it is.

    known_texts: identity values already read, which are never amounts."""
    part3_left = min((bb["x0"] for k, bb in label_bboxes.items()
                      if k.startswith("box_")), default=float("inf"))
    money_top = min((bb.get("doctop", bb["top"]) for k, bb in label_bboxes.items()
                     if k.startswith(("liability_", "capital_"))), default=float("inf"))
    percent_signs = [w for w in all_words if w["text"] == "%" and "form_field" not in w]
    lines = {}
    for w in all_words:
        if "form_field" in w and id(w) not in claimed_ids:
            lines.setdefault(w["form_line"], []).append(w)

    found = []
    for line in lines.values():
        texts = [w["text"] for w in line]
        found_here = [t for t in texts
                      if ("," in t or t.startswith("(")) and is_amount_word(t)]
        amount = form_line_amount(texts)
        x0, top, x1, bottom = line[0]["form_rect"]
        if amount and not found_here:
            in_money_area = _center_x(line[0]) >= part3_left or top >= money_top
            is_percent = any(0 <= p["x0"] - x1 <= 10 and top <= _mid(p) <= bottom
                             for p in percent_signs)
            is_id = " ".join(texts) in known_texts or re.fullmatch(r"\d{9}", amount)
            if in_money_area and not is_percent and not is_id:
                found_here = [amount]
        found.extend(found_here)
    return found


def unread_form_lines(section_words: list) -> list:
    """Typed form-field lines in a multi-code section that are neither a full
    code and amount nor already reported as an amount with no code ("Z STMT")."""
    unread = []
    for line in _words_to_lines([w for w in section_words if "form_field" in w]):
        match = _MULTI_CODE_RE.match(line)
        if match and match.end() == len(line):
            continue
        if not match and _amounts_without_code(line):
            continue
        unread.append(line)
    return unread
