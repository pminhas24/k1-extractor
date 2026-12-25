"""Pages without text to read: scans, blank pages, and scans with recognised text."""

TEXT, SCAN, RECOGNISED, BLANK = "text", "scan", "recognised", "blank"

_FEW_WORDS = 20          # a scanner's stamp or a page number, not a form
_HARDLY_ANY = 5          # the same on a page whose text was turned into drawn shapes
_SCAN_COVER = 0.5        # share of the page under pictures
_FULL_COVER = 0.8


def readable_words(words: list) -> int:
    """How many words have letters or digits. "(cid:12)" stands for a character
    whose meaning the PDF doesn't say."""
    return sum(1 for w in words
               if any(c.isalnum() for c in w["text"]) and "(cid:" not in w["text"])


def _picture_cover(page) -> float:
    """Share of the page covered by pictures. A scan can be stored as several strips."""
    width, height = float(page.width), float(page.height)
    area = 0.0
    for image in page.images:
        w = min(float(image["x1"]), width) - max(float(image["x0"]), 0.0)
        h = min(float(image["bottom"]), height) - max(float(image["top"]), 0.0)
        area += max(w, 0.0) * max(h, 0.0)
    return min(area / (width * height), 1.0)


def page_look(page, words: list) -> str:
    """TEXT, SCAN, RECOGNISED (a full-page picture with text on it) or BLANK.
    words: everything readable on the page, typed form fields included."""
    count = readable_words(words)
    try:
        cover = _picture_cover(page)
        shapes = bool(page.curves)
        drawn = bool(words or page.images or shapes or page.lines or page.rects)
    except Exception:
        cover, shapes, drawn = 0.0, False, True      # can't tell: never call it blank
    if not count:
        return SCAN if drawn else BLANK
    if count < _FEW_WORDS and cover >= _SCAN_COVER or count < _HARDLY_ANY and shapes:
        return SCAN
    return RECOGNISED if cover >= _FULL_COVER else TEXT
