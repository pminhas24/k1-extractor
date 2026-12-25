"""Pages without text to read: scans, blank pages, and scans with recognised text."""
import re

TEXT, SCAN, RECOGNISED, PICTURE, BLANK = "text", "scan", "recognised", "picture", "blank"

_FEW_WORDS = 20          # a scanner's stamp or a page number, not a form
_HARDLY_ANY = 5          # the same on a page whose text was turned into drawn shapes
_LARGE_COVER = 0.3       # share of the page under pictures; a logo covers far less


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


def _is_white(color) -> bool:
    """Is it white in gray, RGB or CMYK? Anything unknown is not."""
    if isinstance(color, (int, float)):
        color = (color,)
    try:
        parts = [float(c) for c in color]
    except (TypeError, ValueError):
        return False
    return parts == [0.0] * 4 if len(parts) == 4 else len(parts) in (1, 3) and all(p >= 0.99 for p in parts)


def _can_be_seen(shape: dict) -> bool:
    return bool(shape.get("fill") and not _is_white(shape.get("non_stroking_color"))
                or shape.get("stroke") and not _is_white(shape.get("stroking_color")))


_INVISIBLE_RE = re.compile(rb"\b3\s+Tr\b")


def _resolved(obj):
    return obj.resolve() if hasattr(obj, "resolve") else obj


def _has_invisible_layer(page) -> bool:
    """OCRmyPDF, for one, keeps the recognised text in a form object of its own."""
    objects = _resolved((_resolved(page.page_obj.resources) or {}).get("XObject")) or {}
    for obj in map(_resolved, objects.values()):
        subtype = _resolved(obj.attrs.get("Subtype"))
        if str(getattr(subtype, "name", subtype)).strip("/") == "Form" and _INVISIBLE_RE.search(obj.get_data()):
            return True
    return False


def _text_is_hidden(page) -> bool:
    """Is the page's text invisible or painted over by a picture? That is how
    software adds recognised text to a scan. True when it can't be told."""
    try:
        commands = b"\n".join(_resolved(c).get_data() for c in page.page_obj.contents)
        commands = re.sub(rb"\((?:\\.|[^\\()])*\)", b"()", commands, flags=re.DOTALL)
        if _INVISIBLE_RE.search(commands) or _has_invisible_layer(page):
            return True
        text = re.search(rb"\bT[jJ]\b", commands)
        return text is None or re.search(rb"\b(?:Do|BI)\b", commands[text.end():]) is not None
    except Exception:
        return True


def page_look(page, words: list) -> str:
    """TEXT, SCAN, RECOGNISED (a scan with text added by software), PICTURE (ordinary
    text on a large picture) or BLANK.
    words: everything readable on the page, typed form fields included."""
    count = readable_words(words)
    try:
        cover = _picture_cover(page)
        shapes = any(_can_be_seen(c) for c in page.curves)
        drawn = bool(words or page.images or shapes or page.annots
                     or any(_can_be_seen(s) for s in page.lines + page.rects))
    except Exception:
        cover, shapes, drawn = 0.0, False, True      # can't tell: never call it blank
    if not count:
        return SCAN if drawn else BLANK
    if count < _FEW_WORDS and cover >= _LARGE_COVER or count < _HARDLY_ANY and shapes:
        return SCAN
    if cover < _LARGE_COVER:
        return TEXT
    return RECOGNISED if _text_is_hidden(page) else PICTURE
