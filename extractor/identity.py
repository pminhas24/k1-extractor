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

_ZIP = r"\d{5}(?:-\d{4})?"
# "Faketown, ZZ 00000", "Faketown, Texas 00000", or a street, city and ZIP on one line.
_CITY_LINE_RE = re.compile(rf"(?:\b[A-Z]{{2}}\.?,?|,\s*[A-Za-z][A-Za-z. ]+)\s+{_ZIP}$")
_BARE_CITY_RE = re.compile(rf"^[^\d]+\s{_ZIP}$")
_CITY_STATE_RE = re.compile(r"^[A-Za-z .'-]+,\s*([A-Z]{2})\.?$")
# Two capitals after a comma that are a person's or firm's title, not a state.
_TITLES = frozenset({"MD", "PA", "PC", "JD", "LP", "SA", "SE", "AG", "NV", "RN", "JR", "SR", "II", "IV"})
_CARE_OF_RE = re.compile(r"^(?:c/o|attn|care of)\b", re.IGNORECASE)
_UNIT = r"(?:suite|ste|apt|unit|floor|fl|room|rm)\.?\s*#?\w*\d\w*"
_MAIL_LINE_RE = re.compile(
    rf"^(?:p\.?\s*o\.?\s+box\s*#?\w*\d|(?:rr|hc|rural route)\s*#?\d+\s+box\b"
    rf"|(?:mc|ms|pmb|mail code|mail stop)\s*#?\d\w*$|{_UNIT}(?:,|$))"
    rf"|,\s*(?:{_UNIT}|\d+(?:st|nd|rd|th) floor)$", re.IGNORECASE)
_POSTAL_LINE_RE = re.compile(r"^(?:\d|p\.?\s*o\.?\s+box\s*#?\d)", re.IGNORECASE)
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


# What an answer beside a label may start with, as in "Distributions see statement".
_REFERENCE_WORDS = frozenset({
    "see", "stmt", "statement", "sch", "schedule", "attached", "note", "form", "various", "none"})
_MARKER_RE = re.compile(r"^(?:\d|[A-N]\d?\.?$)")


def _stands_alone(bbox: dict, printed_words: list) -> bool:
    """True when a label is a label, not words inside a name such as "Test Credits
    Fund": nothing but its box number or item letter before it, and no text but
    a reference after it."""
    ids = {id(w) for w in bbox["words"]}
    last = bbox["words"][-1]
    for w in printed_words:
        if id(w) in ids:
            continue
        before = 0 <= bbox["x0"] - w["x1"] <= 30 and abs(_doctop(w) - _doctop(bbox)) < 4
        after = 0 <= w["x0"] - last["x1"] <= 30 and abs(_doctop(w) - _doctop(last)) < 4
        if before and not _MARKER_RE.match(w["text"]):
            return False
        if after and any(c.isalpha() for c in w["text"]) and not (
                w["text"].startswith("(")
                or w["text"].lower().strip(".,:()") in _REFERENCE_WORDS):
            return False
    return True


def item_area_bottom(printed_words: list, label_bbox: dict, value_labels: list,
                     right_limit: float) -> float:
    """doctop where the item under label_bbox ends: the next lettered item, or a
    box, capital or liability label in the same column, whichever comes first."""
    top = _doctop(label_bbox) + 3
    label_bottom = top - 3 + label_bbox["bottom"] - label_bbox["top"]
    ends = [label_bottom + _ITEM_AREA_MAX]
    ends += [_doctop(bb) for bb in value_labels
             if _doctop(bb) > top and bb["x0"] < right_limit
             and _stands_alone(bb, printed_words)]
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


def tin_words(words: list) -> list:
    """Those words of a line that make up the SSN or EIN find_tin finds in it."""
    match = _TIN_RE.search(" ".join(w["text"] for w in words))
    found, at = [], 0
    for w in words:
        if match and at < match.end() and at + len(w["text"]) > match.start():
            found.append(w)
        at += len(w["text"]) + 1
    return found


def find_tin(text: str) -> str:
    """The SSN or EIN in a line of text, masked or not, or ""."""
    match = _TIN_RE.search(text)
    return match.group(0) if match else ""


def looks_like_address(line: str, next_line: str = "") -> bool:
    """True when the first line of a name-and-address item is not a name.

    Street words and leading numbers also occur in names ("Diane Lane", "1200
    Test Holdings"), so for those the next line decides: a name is followed by
    its street, a street by its city."""
    if _CARE_OF_RE.match(line) or _CITY_LINE_RE.search(line):
        return True
    words = [w.replace(".", "").strip(",;").lower() for w in line.split()]
    legal = bool(_LEGAL_WORDS & set(words))
    if not next_line:
        city = _CITY_STATE_RE.match(line)
        if city and city.group(1) not in _TITLES and not legal:
            return True
    if _MAIL_LINE_RE.search(line):
        return True
    ends_like_street = words[-1] in _STREET_ENDINGS
    before_city = bool(_BARE_CITY_RE.match(next_line))
    if _POSTAL_LINE_RE.match(line):
        if _POSTAL_LINE_RE.match(next_line):
            return False
        if ends_like_street or not legal and before_city:
            return True
        return not (legal or words[-1] in _BUSINESS_ENDINGS)
    return ends_like_street and before_city
