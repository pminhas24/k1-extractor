"""Collect checkbox evidence from a pdfplumber page (no network, pdfplumber only).

Used for Item G on the 2025 Schedule K-1, which is answered with checkboxes.
Three kinds of evidence are gathered, all with document-level `doctop`:

  boxes: small square drawn rects (checked=True only when filled dark, else None)
         and checkbox form-field widgets (checked from their /AS appearance state).
  marks: single check glyphs ("X", "✓", ZapfDingbats/Wingdings characters) and
         short strokes drawn inside a box (a hand-drawn X). Ink that crosses a box
         without clearly belonging to it, and any other character, dark shape, picture
         or note on a box, is a mark with "unclear": the box may be ticked, so it must not count as empty.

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
            and abs(obj["top"] - box["top"]) <= tol and abs(obj["bottom"] - box["bottom"]) <= tol
            # An X from corner to corner is as large as the box, but it isn't its outline.
            and all(abs(a[0] - b[0]) <= 0.1 or abs(a[1] - b[1]) <= 0.1 for a, b in _segments(obj)))
    return on_left or on_right or on_top or on_bottom or same


def _segments(obj) -> list:
    pts = obj.get("pts") or []
    return list(zip(pts, pts[1:]))


def _crosses(obj, box, edge=1.5) -> bool:
    """Does one of the object's lines run through the box, more than along its edge?"""
    low = box["x0"] + edge, box["top"] + edge
    high = box["x1"] - edge, box["bottom"] - edge
    for a, b in _segments(obj):
        enter, leave = 0.0, 1.0
        for axis in (0, 1):
            step = b[axis] - a[axis]
            if abs(step) < 1e-6:
                if not low[axis] <= a[axis] <= high[axis]:
                    enter, leave = 1.0, 0.0
                continue
            ends = sorted(((low[axis] - a[axis]) / step, (high[axis] - a[axis]) / step))
            enter, leave = max(enter, ends[0]), min(leave, ends[1])
        if enter < leave:
            return True
    return False


def _overlaps(obj, box) -> bool:
    return (obj["x0"] < box["x1"] - 1 and obj["x1"] > box["x0"] + 1
            and obj["top"] < box["bottom"] - 1 and obj["bottom"] > box["top"] + 1)


def _slants_beside(obj, box) -> bool:
    """A small slanted stroke right next to the box, such as an X drawn a little off."""
    size = max(box["x1"] - box["x0"], box["bottom"] - box["top"])
    return (any(abs(a[0] - b[0]) > 1 and abs(a[1] - b[1]) > 1 for a, b in _segments(obj))
            and max(obj["x1"] - obj["x0"], obj["bottom"] - obj["top"]) <= 2 * size
            and obj["x0"] < box["x1"] + size and obj["x1"] > box["x0"] - size
            and obj["top"] < box["bottom"] + size / 2 and obj["bottom"] > box["top"] - size / 2)


def _other_ink(page) -> list:
    """Whatever else could be somebody's tick: any character, dark shape, picture or note."""
    notes = [a for a in page.annots or []
             if _name((a.get("data") or {}).get("Subtype")) not in ("Widget", "Link", "Popup")]
    shapes = [r for r in [*(page.rects or []), *(page.curves or [])]
              if r.get("fill") and _is_dark(r.get("non_stroking_color"))]
    return [*(c for c in page.chars or [] if (c.get("text") or "").strip()), *shapes, *(page.images or []), *notes]


def _covers(obj, box, page) -> bool:
    """Is the object on the box? Not when it is the box itself, or the page's background."""
    same = obj.get("object_type") in ("rect", "curve") and all(abs(obj[side] - box[side]) <= 1.0 for side in ("x0", "x1", "top", "bottom"))
    background = (obj["x1"] - obj["x0"] > 0.5 * float(page.width)
                  and obj["bottom"] - obj["top"] > 0.5 * float(page.height))
    return _overlaps(obj, box) and not same and not background


def _belongs_to(obj, box) -> bool:
    """Is the object in the middle of the box and not much larger?"""
    size = max(box["x1"] - box["x0"], box["bottom"] - box["top"])
    return (box["x0"] <= (obj["x0"] + obj["x1"]) / 2 <= box["x1"]
            and box["top"] <= (obj["top"] + obj["bottom"]) / 2 <= box["bottom"]
            and max(obj["x1"] - obj["x0"], obj["bottom"] - obj["top"]) <= 2 * size)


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
            if inside and not _is_border(obj, box) or _crosses(obj, box) and _belongs_to(obj, box):
                marks.append(_bbox(obj, offset, source="stroke"))
                break
        else:
            marks += [_bbox(box, offset, source="stroke", unclear=True) for box in boxes if _crosses(obj, box)]
            if any(_slants_beside(obj, box) for box in boxes):
                marks.append(_bbox(obj, offset, source="stroke"))      # which box it means isn't clear

    marks += [_bbox(box, offset, source="stroke", unclear=True) for box in boxes
              if any(_covers(obj, box, page) for obj in _other_ink(page))]
    return {"boxes": boxes, "marks": marks}
