"""Read values typed into a fillable PDF's text fields (pdfplumber only).

A fillable K-1 that was saved without "flattening" keeps its values in form
fields, which page.extract_words() does not return. collect_form_words turns
each filled field into word dicts placed at the field's own position, so the
normal label and column rules decide which box a value belongs to. The words
carry extra keys:

  form_field: the field's name (marks the word as typed, not printed)
  form_line:  same id for all words on one line of one field
  form_rect:  the field's box as (x0, top, x1, bottom), top/bottom in doctop

Anything that can't be read or placed is returned as a problem, and becomes a
warning. A filled field never just disappears.
"""
from pdfplumber.utils.pdfinternals import decode_text, resolve

_HIDDEN_FLAGS = 0x02 | 0x20      # annotation flags Hidden and NoView
_MULTILINE_FLAG = 1 << 12        # text-field flag Multiline
_CHAR_WIDTH = 5.0                # rough width of a 10pt character
_LINE_HEIGHT = 10.0
_MAX_PARENTS = 16                # field tree depth limit, so a loop can't hang us


def _inherited(data: dict, key: str):
    """A field attribute, looked up through the field's parents (PDF 12.7.3)."""
    for _ in range(_MAX_PARENTS):
        value = resolve(data.get(key))
        if value is not None:
            return value
        data = resolve(data.get("Parent"))
        if not isinstance(data, dict):
            return None
    return None


def _text(value) -> str:
    """A field's /V as text. Raises ValueError for kinds that hold no text."""
    value = resolve(value)
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):          # multi-select choice field
        return " ".join(_text(v) for v in value)
    if isinstance(value, (int, float)):
        return str(value)
    if hasattr(value, "get_data"):                # long text stored as a stream
        value = value.get_data()
    if isinstance(value, bytes) and value.startswith(b"\xef\xbb\xbf"):
        return value[3:].decode("utf-8", errors="replace")
    if isinstance(value, (bytes, str)):
        return decode_text(value)
    raise ValueError("unsupported field value")


def _already_printed(text: str, annot: dict, printed_words: list) -> bool:
    """True when the page itself also shows this value inside the field's box."""
    inside = {
        w["text"] for w in printed_words
        if annot["x0"] - 2 <= (w["x0"] + w["x1"]) / 2 <= annot["x1"] + 2
        and annot["top"] - 2 <= (w["top"] + w["bottom"]) / 2 <= annot["bottom"] + 2
    }
    return all(token in inside for token in text.split())


def _place(text: str, annot: dict, multiline: bool, name: str, offset: float) -> list:
    """Word dicts for a field's text, laid out inside the field's box."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    height = annot["bottom"] - annot["top"]
    if len(lines) > 1 or multiline:
        top, step = annot["top"] + 2, min(_LINE_HEIGHT + 2, (height - 2) / len(lines))
    else:
        top, step = (annot["top"] + annot["bottom"] - min(_LINE_HEIGHT, height)) / 2, 0.0
    line_height = min(_LINE_HEIGHT, step or height)
    words = []
    for n, line in enumerate(lines):
        width = min(_CHAR_WIDTH, (annot["x1"] - annot["x0"] - 4) / max(len(line), 1))
        line_top = top + n * step
        pos = 0
        for token in line.split():
            pos = line.index(token, pos)
            x0 = annot["x0"] + 2 + pos * width
            pos += len(token)
            words.append({
                "text": token, "x0": x0, "x1": x0 + len(token) * width,
                "top": line_top, "bottom": line_top + line_height,
                "doctop": offset + line_top, "upright": True, "direction": 1,
                "form_field": name,
                "form_line": (offset, annot["x0"], annot["top"], n),
                "form_rect": (annot["x0"], offset + annot["top"],
                              annot["x1"], offset + annot["bottom"]),
            })
    return words


def collect_form_words(page, printed_words: list) -> dict:
    """Return {"words": [...], "problems": [str, ...], "fields": int} for one page.

    fields counts the page's form fields of any kind, filled or not."""
    offset = float(getattr(page, "initial_doctop", 0) or 0)
    words, problems, fields = [], [], 0
    try:
        annots = list(page.annots or [])
    except Exception:
        return {"words": [], "fields": 0,
                "problems": [f"the form fields on page {page.page_number} could not be read"]}

    for annot in annots:
        name = "unnamed"
        try:
            data = annot.get("data") or {}
            if getattr(resolve(data.get("Subtype")), "name", "") != "Widget":
                continue
            fields += 1
            if getattr(_inherited(data, "FT"), "name", "") not in ("Tx", "Ch"):
                continue      # checkboxes: see extractor/checkboxes.py
            if int(resolve(data.get("F")) or 0) & _HIDDEN_FLAGS:
                continue
            name = _text(_inherited(data, "T")) or name
            text = _text(_inherited(data, "V")).replace("\x00", "")
            if not text.strip() or _already_printed(text, annot, printed_words):
                continue
            if annot["x1"] - annot["x0"] <= 4 or annot["bottom"] - annot["top"] <= 4:
                problems.append(f"the form field with \"{text.strip()}\" on page "
                                f"{page.page_number} has no usable position")
                continue
            multiline = bool(int(_inherited(data, "Ff") or 0) & _MULTILINE_FLAG)
            words.extend(_place(text, annot, multiline, name, offset))
        except Exception:
            problems.append(f"form field \"{name}\" on page {page.page_number} could not be read")
    return {"words": words, "problems": problems, "fields": fields}


def has_form(pdf) -> bool:
    """True when the PDF declares form fields (AcroForm fields or an XFA form)."""
    try:
        form = resolve(pdf.doc.catalog.get("AcroForm"))
        return isinstance(form, dict) and bool(resolve(form.get("Fields")) or form.get("XFA"))
    except Exception:
        return False
