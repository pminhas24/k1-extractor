"""Items B, E and F: where each item's own area ends, and what may be read there.

A blank item must come back blank. Without these checks the first text below a
blank item (the next item's label, or the address under a missing name) was
returned as its value.
"""
import re

_ITEM_AREA_MAX = 60.0     # no item B, E or F answer reaches further below its label

# How the lettered items on the left half of the form start: letter, first word.
_ITEM_STARTS = {
    "A": ("partnership's",), "B": ("partnership's",), "C": ("irs",), "D": ("check",),
    "E": ("partner's",), "F": ("name",), "G": ("general",),
    "H": ("general", "domestic"), "H1": ("domestic",), "H2": ("if",),
    "I": ("what",), "I1": ("what",), "I2": ("if",),
}

# An SSN or EIN as printed: dashes, spaces or nothing between the groups, and
# leading digits possibly masked. The last four must be real digits.
_MASK = r"[\dXx*•●#]"
_TIN_RE = re.compile(
    rf"(?<![\w*•●#-])(?:{_MASK}{{3}}[-– ]{_MASK}{{2}}[-– ]\d{{4}}"
    rf"|{_MASK}{{2}}[-– ]{_MASK}{{3}}\d{{4}}"
    rf"|{_MASK}{{5}}\d{{4}})(?![\w*•●#-])")

_CITY_LINE_RE = re.compile(r"\b[A-Z]{2}\.?,?\s+\d{5}(?:-\d{4})?$")
_ADDRESS_START_RE = re.compile(
    r"^(?:p\.?\s*o\.?\s+box\b|c/o\b|attn\b|care of\b"
    r"|(?:suite|ste|apt|unit|floor|room|rm)\.?\s*#?\d)", re.IGNORECASE)
_POSTAL_LINE_RE = re.compile(r"^(?:\d|p\.?\s*o\.?\s+box\b)", re.IGNORECASE)
_LEGAL_WORDS = frozenset({
    "llc", "llp", "lp", "lllp", "pllc", "inc", "corp", "ltd", "trust", "estate"})
_BUSINESS_ENDINGS = _LEGAL_WORDS | {
    "partners", "partnership", "company", "co", "fund", "holdings", "associates",
    "ventures", "group", "foundation", "investments", "properties", "capital"}
_STREET_ENDINGS = frozenset({
    "st", "street", "ave", "avenue", "rd", "road", "dr", "drive", "ln", "lane", "blvd",
    "boulevard", "ct", "court", "pl", "place", "plaza", "way", "pkwy", "parkway", "hwy",
    "highway", "cir", "circle", "ter", "terrace"})


def _doctop(obj: dict) -> float:
    return obj.get("doctop", obj["top"])


def item_area_bottom(printed_words: list, label_bbox: dict, other_labels: list,
                     right_limit: float) -> float:
    """doctop where the item under label_bbox ends: the next lettered item, or
    any other known label in the same column, whichever comes first."""
    top = _doctop(label_bbox) + 3
    label_bottom = top - 3 + label_bbox["bottom"] - label_bbox["top"]
    ends = [label_bottom + _ITEM_AREA_MAX]
    ends += [_doctop(bb) for bb in other_labels
             if _doctop(bb) > top and bb["x0"] < right_limit]
    for w in printed_words:
        starts = _ITEM_STARTS.get(w["text"].rstrip("."))
        if not starts or _doctop(w) <= top or w["x0"] >= right_limit:
            continue
        # A check mark can be printed between "G" and "General", hence the width.
        if any(v["text"].lower().replace("’", "'").rstrip(",") in starts
               and 0 < v["x0"] - w["x1"] <= 40 and abs(_doctop(v) - _doctop(w)) < 4
               for v in printed_words):
            ends.append(_doctop(w))
    return min(ends)


def find_tin(text: str) -> str:
    """The SSN or EIN in a line of text, masked or not, or ""."""
    match = _TIN_RE.search(text)
    return match.group(0) if match else ""


def looks_like_address(line: str, next_line: str = "") -> bool:
    """True when the first line of a name-and-address item is not a name.

    A line starting with a number is a name only if it ends like a business
    ("1200 Test Holdings") or a street line still follows it."""
    if _CITY_LINE_RE.search(line) or _ADDRESS_START_RE.match(line):
        return True
    words = [w.replace(".", "").strip(",;").lower() for w in line.split()]
    if _LEGAL_WORDS & set(words) or words[-1] in _BUSINESS_ENDINGS:
        return False
    if _POSTAL_LINE_RE.match(line):
        return not _POSTAL_LINE_RE.match(next_line)
    return words[-1] in _STREET_ENDINGS and bool(_CITY_LINE_RE.search(next_line))
