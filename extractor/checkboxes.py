"""Collect checkbox evidence from a pdfplumber page (no network, pdfplumber only).

Used for Item G on the 2025 Schedule K-1, which is answered with checkboxes.
Three kinds of evidence are gathered, all with document-level `doctop`:

  boxes: small square drawn rects (checked=True only when filled dark, else None)
         and checkbox form-field widgets (checked from their /AS appearance state).
  marks: single check glyphs ("X", "✓", ZapfDingbats/Wingdings characters) and
         short strokes drawn inside a box (a hand-drawn X).

collect_checkboxes never raises: any failure returns empty evidence, and the
Item G reader then reports the field as unreadable instead of guessing.
"""
from extractor.field_extractor import MARK_TEXTS

_BOX_MIN, _BOX_MAX = 4.0, 16.0
_DINGBAT_FONT_HINTS = ("zapfdingbats", "zadb", "dingbat", "wingding")


def _name(value) -> str:
    """PSLiteral / bytes / str -> plain str ('' for None)."""
    if value is None:
        return ""
    name = getattr(value, "name", value)
    if isinstance(name, bytes):
        name = name.decode("latin-1", errors="replace")
    return str(name).lstrip("/")


def _is_dark(color) -> bool:
    if color is None:
        return False
    if isinstance(color, (int, float)):
        color = (color,)
    try:
        vals = [float(c) for c in color]
    except (TypeError, ValueError):
        return False
    if len(vals) == 1:          # gray: 0 = black
        return vals[0] < 0.5
    if len(vals) == 3:          # rgb
        return max(vals) < 0.5
    if len(vals) == 4:          # cmyk: high K or heavy ink
        return vals[3] > 0.5 or sum(vals[:3]) > 1.5
    return False


def _is_square(x0, top, x1, bottom) -> bool:
    w, h = x1 - x0, bottom - top
    return _BOX_MIN <= w <= _BOX_MAX and _BOX_MIN <= h <= _BOX_MAX and abs(w - h) <= 3.0


def _bbox(obj, offset, **extra) -> dict:
    d = {"x0": float(obj["x0"]), "x1": float(obj["x1"]),
         "top": float(obj["top"]), "bottom": float(obj["bottom"]),
         "doctop": float(offset) + float(obj["top"])}
    d.update(extra)
    return d


def _is_border(obj, box, tol=1.0) -> bool:
    """True for a stroke that lies on the box's own edge (part of the box outline)."""
    on_left = abs(obj["x0"] - box["x0"]) <= tol and abs(obj["x1"] - box["x0"]) <= tol
    on_right = abs(obj["x0"] - box["x1"]) <= tol and abs(obj["x1"] - box["x1"]) <= tol
    on_top = abs(obj["top"] - box["top"]) <= tol and abs(obj["bottom"] - box["top"]) <= tol
    on_bottom = abs(obj["top"] - box["bottom"]) <= tol and abs(obj["bottom"] - box["bottom"]) <= tol
    same = (abs(obj["x0"] - box["x0"]) <= tol and abs(obj["x1"] - box["x1"]) <= tol
            and abs(obj["top"] - box["top"]) <= tol and abs(obj["bottom"] - box["bottom"]) <= tol)
    return on_left or on_right or on_top or on_bottom or same


def collect_checkboxes(page) -> dict:
    try:
        return _collect(page)
    except Exception:
        return {"boxes": [], "marks": []}


def _collect(page) -> dict:
    offset = float(getattr(page, "initial_doctop", 0) or 0)
    boxes, marks = [], []

    for r in list(page.rects or []):
        if _is_square(r["x0"], r["top"], r["x1"], r["bottom"]):
            filled = bool(r.get("fill")) and _is_dark(r.get("non_stroking_color"))
            boxes.append(_bbox(r, offset, checked=True if filled else None, source="rect"))

    for a in list(page.annots or []):
        data = a.get("data") or {}
        if _name(data.get("Subtype")) != "Widget":
            continue
        ft = _name(data.get("FT"))
        state = _name(data.get("AS"))
        if ft and ft != "Btn":
            continue
        if not ft and not state:
            continue   # not recognisably a checkbox
        if not _is_square(a["x0"], a["top"], a["x1"], a["bottom"]):
            continue
        checked = bool(state) and state != "Off"
        boxes.append(_bbox(a, offset, checked=checked, source="widget"))

    for c in list(page.chars or []):
        text = (c.get("text") or "").strip()
        if not text:
            continue
        font = (c.get("fontname") or "").lower()
        dingbat = any(h in font for h in _DINGBAT_FONT_HINTS)
        if text in MARK_TEXTS or dingbat:
            # Plain "X"/"x" characters also occur inside ordinary words, so they
            # only count when they sit inside a checkbox; a dingbat glyph is a
            # check mark wherever it is.
            marks.append(_bbox(c, offset, source="glyph", standalone=dingbat))

    drawn_boxes = [b for b in boxes if b["source"] == "rect"]
    for obj in list(page.lines or []) + list(page.curves or []):
        for box in drawn_boxes:
            inside = (obj["x0"] >= box["x0"] - 1.5 and obj["x1"] <= box["x1"] + 1.5
                      and obj["top"] >= box["top"] - 1.5 and obj["bottom"] <= box["bottom"] + 1.5)
            if inside and not _is_border(obj, box):
                marks.append(_bbox(obj, offset, source="stroke"))
                break

    return {"boxes": boxes, "marks": marks}
