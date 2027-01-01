"""The exports: Excel (one sheet, a tab per K-1, or one file per PDF), CSV and the
rows of the printed review sheets.

Rows and their visibility are planned once (_plan), so the workbook and the counts
shown on the Export screen always agree.
"""
import csv
import io
import math
import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.worksheet.pagebreak import Break

from checks import full_id, plain_name
from extractor.field_map import FIELD_MAP
from extractor.models import FieldValue
from form_labels import GROUPS, PERCENT_FIELDS, TEXT_FIELDS, field_name, form_item, problem_text, review_notes

LAYOUTS = ("sheet", "tabs", "files")
ID_FIELDS = ("partner_ein", "partnership_ein")
ALL_FIELDS = tuple(key for _, _, keys in GROUPS for key in keys)
K1S_ACROSS = 4

CHECK_FIRST = "Please check these values against the PDF before using them."
READ, CHECK, CORRECTED = "Read from PDF", "Check", "Corrected by hand"
BLANK = "—"

_ACCENT = "0B6B5D"
_AMBER = PatternFill("solid", fgColor="FFE3A3")
_HEADER = PatternFill("solid", fgColor=_ACCENT)
_SECTION = PatternFill("solid", fgColor="E6F2EF")
_THIN = Side(style="thin", color="D9E0DE")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


@dataclass(frozen=True)
class Choice:
    """Which fields to show: "filled", "all", or "choose" (only the picked ones)."""
    show: str = "filled"
    picked: frozenset = frozenset()

    @property
    def left_out(self) -> frozenset:
        """ID numbers that must not be anywhere in the file, not even hidden."""
        return frozenset(ID_FIELDS) - self.picked if self.show == "choose" else frozenset()

    def hides(self, key: str, filled: bool) -> bool:
        if self.show == "choose":
            return key not in self.picked
        return self.show == "filled" and not filled


# ---------------------------------------------------------------- amounts and text

# Dollar amounts as printed or typed: 12000, 1,234.56, $1,234, -250, (1,234).
_AMOUNT_RE = re.compile(r"\$?(\()?\$?(-)?\$?((?:\d{1,3}(?:,\d{3})+|\d+|(?=\.\d))(\.\d{1,2})?)(\))?")


def _amount(text: str):
    """The number in the text, or None when it isn't clearly one amount."""
    text = re.sub(r"(?<=[($-])\s+|\s+(?=[)-])", "", text.strip())     # "( 500 )", "- 500"
    if re.fullmatch(r"\$?[\d,.]+-", text):
        text = "-" + text[:-1]      # "500-", as some accounting software prints it
    match = _AMOUNT_RE.fullmatch(text)
    if not match:
        return None
    opening, minus, digits, cents, closing = match.groups()
    if bool(opening) != bool(closing) or (opening and minus):
        return None
    digits = digits.replace(",", "")
    number = float(digits) if cents else int(digits)
    return -number if opening or minus else number


def _percent(text: str):
    """A percentage as printed ("33.333333") or typed ("33.3%"), or None."""
    match = re.fullmatch(r"(\d{1,3}(?:\.\d*)?|\.\d+)\s*%?", text.strip())
    return float(match.group(1)) if match else None


# What can stand between the digits of an ID number: spaces, any kind of dash, . _ /
_GAP = r"[\s\-\u2010-\u2015\u2212_./]{0,3}"
_ID_RE = re.compile(
    rf"(?<!\d)(?!\d{{5}}\s*[-\u2010-\u2015]\s*\d{{4}}(?!\d))"      # a ZIP+4 code is not an ID
    rf"(?:\d{{3}}{_GAP}\d{{2}}{_GAP}\d{{4}}|\d{{2}}{_GAP}\d{{7}})(?!\d)"
    rf"|(?<!\w)[Xx*#](?:{_GAP}[Xx*#]){{4,}}{_GAP}\d{{4}}(?!\d)")      # masked: XXX-XX-1234


class _Redactor:
    """Takes ID numbers that were left out of a file out of all its other text too."""

    def __init__(self, results, left_out):
        self.active = bool(left_out)
        numbers = {str(v) for r in results for key in left_out
                   for v in (_value(r, key).value, getattr(r, key)) if v}
        patterns = []
        for number in numbers:
            digits = re.sub(r"\D", "", number)
            if len(digits) >= 8:       # 9, or a digit too few or too many typed by hand
                patterns.append(_GAP.join(digits))
            if digits != number and len(digits) >= 4:
                # As typed. For a masked number (XXX-XX-1234) that is all: the four
                # digits on their own could be a real amount.
                patterns.append(re.escape(number))
        self.known = re.compile(
            "|".join(rf"(?<!\d){p}(?!\d)" for p in sorted(patterns, key=len, reverse=True))) if patterns else None

    def is_known(self, text: str) -> bool:
        """A left-out number sitting in an amount box is text to remove, not an amount."""
        return bool(self.known and "." not in text and self.known.fullmatch(text.strip()))

    def __call__(self, text: str) -> str:
        if not self.active:
            return text
        if self.known:
            text = self.known.sub("[left out]", text)
        return _ID_RE.sub("[left out]", text)

    def name(self, text: str) -> str:
        """The same for a tab or file name, where the number just goes."""
        return self(text).replace("[left out]", "")


def _without_ids(text: str) -> str:
    """For file and tab names, which never carry an ID number."""
    return re.sub(r"\s{2,}", " ", _ID_RE.sub("", ILLEGAL_CHARACTERS_RE.sub("", text))).strip(" -_.,'")


def _unique(name: str, used: set, limit: int) -> str:
    """name, or "name (2)" and so on. Excel and Windows ignore case, so this does too."""
    candidate, n = name[:limit].strip(), 1
    while candidate.lower() in used:
        n += 1
        suffix = f" ({n})"
        candidate = name[:limit - len(suffix)].strip() + suffix
    used.add(candidate.lower())
    return candidate


_INVALID_SHEET_RE = re.compile(r"[\\/:?*\[\]\x00-\x1f]")


def sanitize_sheet_name(name: str) -> str:
    """Strip characters Excel refuses, and ID numbers, and truncate to 31 characters."""
    return _without_ids(_INVALID_SHEET_RE.sub("", name))[:31].strip(" '")


# ----------------------------------------------------------------- what is on a K-1

def _value(result, key: str):
    """The FieldValue (or list of codes) for one field; blank when it is missing."""
    fv = result.fields.get(key)
    if fv is None and key == "tax_year":
        return FieldValue("" if result.tax_year == "unknown" else result.tax_year, "high")
    if fv is None:
        text = getattr(result, key, "") or ""      # names and ID numbers
        return FieldValue(text, "high" if text else "not_found")
    return fv


def _is_low(fv) -> bool:
    return fv.confidence == "low" and not fv.corrected


@dataclass
class _K1:
    """One readable K-1 with its warnings worked out once."""
    result: object
    notes: list
    flagged: set = field(init=False)     # fields that must stay visible
    unplaced: set = field(init=False)    # letter-code boxes whose warning is about no listed code

    def __post_init__(self):
        self.flagged = {n["field"] for n in self.notes if n["field"]}
        if any(n["group"] == "capital" for n in self.notes):
            self.flagged |= {k for k in FIELD_MAP if k.startswith("capital_")}
        self.unplaced = {
            key for key in self.flagged if FIELD_MAP.get(key, {}).get("multi_code")
            and not any(_is_low(mc) for mc in self.codes(key).values())}

    def codes(self, key: str) -> dict:
        """{(code, occurrence): value} for a letter-code box."""
        fv, found = _value(self.result, key), {}
        for mc in fv if isinstance(fv, list) else []:
            n = 0
            while (mc.code, n) in found:
                n += 1
            found[(mc.code, n)] = mc
        return found

    def cell(self, key: str, code) -> tuple:
        """(text, status) for one row of this K-1."""
        if code is None:
            fv = _value(self.result, key)
            if isinstance(fv, list):
                fv = None
            check = key in self.flagged and not key.startswith("capital_")
            if key.startswith("capital_"):
                check = any(n["field"] == key or (n["group"] == "capital" and key == "capital_ending")
                            for n in self.notes)
        else:
            fv, check = self.codes(key).get(code), False
        text = fv.value if fv else ""
        if check or (fv and _is_low(fv)):
            return text, CHECK
        if fv and fv.corrected:
            return text, CORRECTED
        return text, READ if text else ""

    @property
    def status(self) -> str:
        if self.notes:
            return CHECK
        values = [v for fv in self.result.fields.values() for v in (fv if isinstance(fv, list) else [fv])]
        return CORRECTED if any(v.corrected for v in values) else READ

    @property
    def title(self) -> str:
        return self.result.partner_name or "Partner name missing"


@dataclass
class _Row:
    key: str
    item: str
    name: str
    cells: list      # (text, status) per K-1
    hidden: bool


def _plan(k1s: list, choice: Choice) -> list:
    """[(section title, [_Row, ...]), ...] for K-1s shown side by side."""
    sections = []
    for _, title, keys in GROUPS:
        rows = []
        for key in keys:
            if key in choice.left_out:
                continue
            flagged = any(key in k.flagged for k in k1s)
            codes = sorted({c for k in k1s for c in k.codes(key)}, key=lambda c: (len(c[0]), c))
            if not codes or any(key in k.unplaced for k in k1s):
                codes = [None, *codes]
            for code in codes:
                cells = [k.cell(key, code) for k in k1s]
                filled = any(text or status for text, status in cells)
                rows.append(_Row(key, f"{form_item(key)} {code[0] if code else ''}".strip(), field_name(key),
                                 cells, hidden=not flagged and choice.hides(key, filled)))
        if rows:
            sections.append((title, rows))
    return sections


def _split(results: list) -> tuple:
    """(readable K-1s, results that could not be read)."""
    return ([_K1(r, review_notes(r.warnings, r.fields)) for r in results if not r.errors],
            [r for r in results if r.errors])


def _blocks(k1s: list) -> list:
    return [k1s[i:i + K1S_ACROSS] for i in range(0, len(k1s), K1S_ACROSS)]


def field_counts(results: list, layout: str, choice: Choice) -> dict:
    """How many fields the export shows and hides, and which are special cases."""
    k1s, _ = _split(results)
    plans = [_plan(b, choice) for b in (_blocks(k1s) if layout == "sheet" else [[k] for k in k1s])]
    shown = {row.key for plan in plans for _, rows in plan for row in rows if not row.hidden}
    named = lambda keys: [f"{form_item(k)} {field_name(k)}".strip() for k in ALL_FIELDS if k in keys]  # noqa: E731
    return {
        "shown": len(shown),
        "hidden": len(ALL_FIELDS) - len(shown) - len(choice.left_out),
        "left_out": named(choice.left_out),
        "kept": named(shown - choice.picked) if choice.show == "choose" else [],
    }


# --------------------------------------------------------------------- writing cells

def _font(size: int = 11, **style) -> Font:
    """Always a name and a size: without them each program picks its own."""
    return Font(name="Calibri", size=size, **style)


# A small gap, so a value and the status beside it don't touch.
_VALUE_SIDE = Alignment(horizontal="right", vertical="center", wrap_text=True, indent=1)
_STATUS_SIDE = Alignment(horizontal="left", vertical="center", indent=1)


class _Sheet:
    """A worksheet with this export's look. All text passes through write()."""

    def __init__(self, ws, redact, widths: list, landscape: bool = False):
        self.ws, self.redact, self.row = ws, redact, 0
        self.widths = widths
        self.indented_from = 99      # the first column whose text is indented
        for i, width in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = width
        ws.sheet_view.showGridLines = False
        ws.page_setup.paperSize = ws.PAPERSIZE_LETTER
        ws.page_setup.orientation = "landscape" if landscape else "portrait"
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.page_margins.left = ws.page_margins.right = ws.page_margins.top = 0.5
        ws.page_margins.bottom = 0.6
        ws.oddFooter.center.text = "Page &P of &N"

    def write(self, column: int, value, keep_ids: bool = False, **style):
        """Text always stays text: values come from other people's PDFs, and
        openpyxl would store "=..." as a live formula and refuses control characters."""
        cell = self.ws.cell(self.row, column)
        if isinstance(value, str):
            value = ILLEGAL_CHARACTERS_RE.sub("", value)
            if not keep_ids:
                value = self.redact(value)
        cell.value = value
        if isinstance(value, str) and value:
            cell.data_type = "s"
            cell.quotePrefix = value.startswith("=")
        for name, setting in {"font": _font(), **style}.items():
            setattr(cell, name, setting)
        return cell

    def line(self, text: str, size: int = 11, **font):
        self.row += 1
        self.write(1, text, font=_font(size=size, **font), alignment=Alignment(vertical="center"))
        self.ws.row_dimensions[self.row].height = size * 1.6
        return self.row

    def header(self, values: list, centered_from: int = 99):
        self.row += 1
        for i, value in enumerate(values, start=1):
            self.write(i, value, font=_font(bold=True, color="FFFFFF"), fill=_HEADER, border=_BORDER,
                       alignment=_VALUE_SIDE if i >= centered_from
                       else Alignment(wrap_text=True, vertical="center", horizontal="left"))
        self.fit_height(values)

    def fit_height(self, values: list):
        """Rows with wrapped text get their height here, so every program shows it all."""
        lines = 1
        for column, (width, value) in enumerate(zip(self.widths, values), start=1):
            width -= 1.5 * (column >= self.indented_from)
            text = str(value)
            length = len(text) + 0.3 * sum(c.isupper() for c in text)    # capitals are wider
            if length > width * 1.05:
                lines = max(lines, math.ceil(length / (width * 0.9)))
        self.ws.row_dimensions[self.row].height = 15 * lines + 3

    def section(self, title: str, columns: int):
        self.row += 1
        for i in range(1, columns + 1):
            self.write(i, title if i == 1 else None, font=_font(bold=True, color=_ACCENT), fill=_SECTION,
                       border=Border(top=_THIN, bottom=_THIN))
        self.ws.row_dimensions[self.row].height = 18

    def value(self, column: int, key: str, text: str, status: str):
        """One K-1 value: a real number where it is one, amber when it needs a check."""
        number = _number(key, text, self.redact)
        cell = self.write(
            column, text or BLANK if number is None else number, keep_ids=key in ID_FIELDS, border=_BORDER,
            font=_font(color=_ACCENT, bold=True) if status == CORRECTED
            else _font(color="000000" if text else "8A9896"),
            alignment=_VALUE_SIDE)
        if number is not None and key in PERCENT_FIELDS:
            cell.number_format = 'General"%"'
        elif number is not None:
            cell.number_format = "#,##0.00;(#,##0.00)" if isinstance(number, float) else "#,##0;(#,##0)"
        if status == CHECK:
            cell.fill = _AMBER

    def hide(self, rows: list):
        """Hide rows in a collapsed outline group, so one click shows them again."""
        for row in rows:
            dimension = self.ws.row_dimensions[row]
            dimension.hidden, dimension.outlineLevel = True, 1
        for row in rows:
            if row + 1 not in rows:
                self.ws.row_dimensions[row + 1].collapsed = True
        if rows:
            self.ws.sheet_format.outlineLevelRow = 1

    def fields(self, sections: list, with_status: bool) -> list:
        """Write planned rows; returns the row numbers to hide."""
        hidden = []
        for title, rows in sections:
            self.section(title, columns=2 + len(rows[0].cells) + with_status)
            if all(row.hidden for row in rows):
                hidden.append(self.row)
            for row in rows:
                self.row += 1
                side = Alignment(vertical="center", wrap_text=True)
                self.write(1, row.item, border=_BORDER, font=_font(color="5A6967"), alignment=side)
                self.write(2, row.name, border=_BORDER, alignment=side)
                for i, (text, status) in enumerate(row.cells):
                    self.value(3 + i, row.key, text, status)
                shown = [row.item, row.name, *(text for text, _ in row.cells)]
                if with_status:
                    status = row.cells[0][1]
                    self.write(4, status, border=_BORDER, alignment=_STATUS_SIDE,
                               **({"fill": _AMBER} if status == CHECK else {}))
                    shown.append(status)
                self.fit_height(shown)
                if row.hidden:
                    hidden.append(self.row)
        return hidden


def _hidden_note(n: int) -> str:
    if not n:
        return ""
    return (f"{n} rows are hidden. Click the 2 at the top left to show them." if n > 1
            else "1 row is hidden. Click the 2 at the top left to show it.")


def _new_sheet(wb, name: str, used: set, redact, widths: list) -> _Sheet:
    return _Sheet(wb.create_sheet(_unique(sanitize_sheet_name(name) or "K-1", used, 31)), redact, widths)


# --------------------------------------------------------------------------- sheets

def _count(n: int, thing: str) -> str:
    return f"{n} {thing}" if n == 1 else f"{n} {thing}s"


def _form_line(result) -> str:
    return f"Schedule K-1 (Form {result.form})" if result.form else "Form not recognised,"


def _not_read(result) -> str:
    other = result.errors and result.errors[0].startswith("Unsupported form")
    return f"Not read: Form {result.form}" if other else "Could not be read"


def _write_side_by_side(sheet: _Sheet, k1s: list, choice: Choice):
    ws = sheet.ws
    sheet.indented_from = 3
    sheet.line("Schedule K-1 (Form 1065) values", 16, bold=True)
    sheet.line(f"{_count(len(k1s), 'K-1')}. {CHECK_FIRST}")
    sheet.line("Amber: check against the PDF. Bold green: corrected by hand.", color="5A6967")
    note_row = sheet.line("")
    hidden, first_header = [], sheet.row + 1
    blocks = _blocks(k1s)
    for n, block in enumerate(blocks):
        if n:
            # Each block of K-1s starts on its own printed page.
            ws.row_breaks.append(Break(id=sheet.row))
            sheet.row += 1
        sheet.header(["On the form", "Field", *(k.title for k in block)], centered_from=3)
        sheet.row += 1
        for i, text in enumerate(["", "Status", *(k.status for k in block)], start=1):
            sheet.write(i, text, border=_BORDER, font=_font(bold=i > 2), fill=_AMBER if text == CHECK else _SECTION,
                        alignment=_VALUE_SIDE if i > 2 else Alignment(horizontal="left", vertical="center"))
        ws.row_dimensions[sheet.row].height = 18
        if not n:
            # With several blocks the names change on the way down, so only
            # the labels and the title stay in view.
            ws.freeze_panes = f"C{first_header if len(blocks) > 1 else sheet.row + 1}"
            if len(blocks) == 1:
                ws.print_title_rows = f"{first_header}:{sheet.row}"
        hidden += sheet.fields(_plan(block, choice), with_status=False)
    sheet.hide(hidden)
    sheet.row = note_row
    sheet.write(1, _hidden_note(len(hidden)), font=_font(bold=True, color=_ACCENT))


def _write_k1(sheet: _Sheet, k1: _K1, choice: Choice, names: dict):
    ws = sheet.ws
    sheet.indented_from = 3
    sheet.line(k1.title, 16, bold=True)
    sheet.line(f"{_form_line(k1.result)} from {_file_label(k1.result, names)}", color="5A6967")
    scan = next((w for w in k1.result.warnings if w.startswith("scan: ")), None)
    if scan:
        sheet.line(sheet.redact(scan.removeprefix("scan: ")), bold=True, color="7A4B00")
    else:
        sheet.line(CHECK_FIRST)
    note_row = sheet.line("")
    sheet.header(["On the form", "Field", "Value", "Status"])
    ws.cell(sheet.row, 3).alignment = _VALUE_SIDE
    ws.freeze_panes = f"C{sheet.row + 1}"
    ws.cell(sheet.row, 4).alignment = _STATUS_SIDE
    ws.print_title_rows = f"1:{sheet.row}"      # the partner's name is on every page
    hidden = sheet.fields(_plan([k1], choice), with_status=True)
    sheet.hide(hidden)
    sheet.row = note_row
    sheet.write(1, _hidden_note(len(hidden)), font=_font(bold=True, color=_ACCENT))


def _write_table(sheet: _Sheet, header: list, rows: list, empty: str):
    """A plain table: rows are lists of (value, style) or plain values."""
    sheet.header(header)
    sheet.ws.freeze_panes = f"A{sheet.row + 1}"
    sheet.ws.print_title_rows = f"{sheet.row}:{sheet.row}"
    if not rows:
        sheet.line(empty)
    for row in rows:
        sheet.row += 1
        for i, value in enumerate(row, start=1):
            keep = header[i - 1] in (field_name(k) for k in ID_FIELDS)
            sheet.write(i, value, keep_ids=keep, border=_BORDER,
                        alignment=Alignment(wrap_text=True, vertical="top",
                                            horizontal="center" if isinstance(value, int) else "left"),
                        **({"fill": _AMBER} if value == CHECK else {}))
        sheet.fit_height(row)


def _write_overview(sheet: _Sheet, results: list, tabs: dict, choice: Choice, names: dict):
    sheet.line("Schedule K-1 overview", 16, bold=True)
    sheet.line(f"{_count(len(results), 'K-1')}. {CHECK_FIRST}")
    ids = {key: key not in choice.left_out for key in ID_FIELDS}
    header = ["Partner", *([field_name("partner_ein")] if ids["partner_ein"] else []),
              "Partnership", *([field_name("partnership_ein")] if ids["partnership_ein"] else []),
              "Form", "Tax year", "Status", "To check", "File"]
    rows = []
    for r in results:
        k1 = _K1(r, review_notes(r.warnings, r.fields))
        rows.append([
            k1.title if not r.errors else _not_read(r),
            *([_value(r, "partner_ein").value] if ids["partner_ein"] else []), r.partnership_name,
            *([_value(r, "partnership_ein").value] if ids["partnership_ein"] else []),
            r.form, _value(r, "tax_year").value, CHECK if r.errors else k1.status, len(k1.notes) + len(r.errors),
            _file_label(r, names)])
    first = sheet.row + 2
    _write_table(sheet, header, rows, "No K-1s.")
    for i, r in enumerate(results):
        if id(r) in tabs:
            cell = sheet.ws.cell(first + i, 1)
            target = tabs[id(r)].replace("'", "''")
            cell.hyperlink = Hyperlink(ref=cell.coordinate, location=f"'{target}'!A1")
            cell.font = _font(color=_ACCENT, underline="single")


def _write_warnings(sheet: _Sheet, results: list, choice: Choice, names: dict):
    sheet.line("What to check", 16, bold=True)
    rows = []
    for r in results:
        who = [_file_label(r, names), r.partner_name or ("Not read" if r.errors else "Partner name missing")]
        for note in review_notes(r.warnings, r.fields):
            key = note["field"]
            message = note["message"]
            if key in choice.left_out:
                message = "This number needs a check against the PDF. It was left out of this file."
            label = "Capital account" if note["group"] == "capital" else "Whole K-1"
            if key:
                label = f"{form_item(key)}: {field_name(key)}"
            rows.append([*who, label, message])
        rows += [[*who, "Whole PDF", problem_text(error)] for error in r.errors]
    _write_table(sheet, ["File", "Partner", "Field", "What to check"], rows, "No warnings.")


# --------------------------------------------------------------------------- totals

def _is_money(key: str) -> bool:
    return key not in TEXT_FIELDS and key not in PERCENT_FIELDS


def _number(key: str, text: str, redact):
    """The number a value is shown as in Excel, or None."""
    if key in TEXT_FIELDS or redact.is_known(text):
        return None
    number = _percent(text) if key in PERCENT_FIELDS else _amount(text)
    if key == "capital_withdrawals" and number is not None:
        number = -abs(number)      # money out, whichever way the PDF prints it
    return number


def _total_rows(k1s: list, choice: Choice, redact) -> tuple:
    """([(item, field, total or None, added, blank, unclear)], fields not picked).
    Only amounts that are clearly read, or typed by hand, are added."""
    rows, not_picked = [], 0
    for key in filter(_is_money, ALL_FIELDS):
        boxes = [k.codes(key) for k in k1s]
        multi = FIELD_MAP[key].get("multi_code")
        found = []
        for code in sorted({c for box in boxes for c, _ in box}, key=lambda c: (len(c), c)) if multi else [None]:
            total, added, blank, unclear = Decimal(0), 0, 0, 0
            for k, box in zip(k1s, boxes, strict=True):
                values = [v for (c, _), v in box.items() if c == code] if multi else [_value(k.result, key)]
                numbers = [None if _is_low(v) else _number(key, v.value, redact) for v in values]
                if None in numbers and any(v.value or _is_low(v) for v in values) or multi and key in k.unplaced:
                    unclear += 1
                elif not numbers or None in numbers:
                    blank += 1
                else:
                    total, added = total + sum(Decimal(str(n)) for n in numbers), added + 1
            if added or unclear:
                found.append((f"{form_item(key)} {code or ''}".strip(), field_name(key),
                              total if added else None, added, blank, unclear))
        unplaced = sum(key in k.unplaced for k in k1s)
        if multi and not found and unplaced:
            found.append((form_item(key), field_name(key), None, 0, len(k1s) - unplaced, unplaced))
        if choice.show == "choose" and key not in choice.picked:
            not_picked += bool(found)
        else:
            rows += found
    return rows, not_picked


def _write_totals(sheet: _Sheet, results: list, choice: Choice):
    k1s, unreadable = _split(results)
    sheet.indented_from = 3
    sheet.ws.freeze_panes = "C2"
    sheet.line("Totals", 16, bold=True)
    sheet.line("Only amounts that could be read clearly, or were typed by hand, are added. Percentages are not added.")
    sheet.line("The last two columns say how many K-1s were left out of each total, and why.", color="5A6967")
    warnings = [w for r in results for w in r.warnings]
    for ok, text in (
            (not unreadable, f"{_count(len(unreadable), 'PDF')} could not be read and {'is' if len(unreadable) == 1 else 'are'} not in these totals."),
            (not any(w.startswith("duplicate:") for w in warnings),
             "A K-1 seems to be here more than once, and each copy is added. See the Warnings tab."),
            (len({_value(k.result, "tax_year").value for k in k1s} - {""}) < 2,
             "These K-1s are for different tax years, and all of them are added together.")):
        if not ok:
            sheet.line(text, bold=True, color="7A4B00")
    groups = defaultdict(list)
    for k in k1s:
        ein, name = (_value(k.result, key).value for key in ("partnership_ein", "partnership_name"))
        # A masked or incomplete EIN can be the same for two partnerships.
        groups[full_id(ein) or (ein, plain_name(name))].append(k)
    blocks = [("All partnerships", "", k1s)]
    for group in groups.values() if len(groups) > 1 else []:
        ein = _value(group[0].result, "partnership_ein").value
        blocks.append((next((n for k in group if (n := _value(k.result, "partnership_name").value)),
                            "Partnership name missing"), "" if "partnership_ein" in choice.left_out else ein, group))
    if len(groups) == 1:
        blocks[0] = (_value(k1s[0].result, "partnership_name").value or "Partnership name missing", "", k1s)
    for title, ein, group in blocks:
        sheet.row += 1
        sheet.line(title, bold=True, color=_ACCENT)
        if ein:
            sheet.row += 1
            sheet.write(1, f"EIN {ein}", keep_ids=True, font=_font(color="5A6967"))
        sheet.line(_count(len(group), "K-1"), color="5A6967")
        sheet.header(["On the form", "Field", "Total", "K-1s added", "Left out: blank", "Left out: unclear"], centered_from=3)
        rows, not_picked = _total_rows(group, choice, sheet.redact)
        for item, name, total, *counts in rows:
            sheet.row += 1
            side = Alignment(vertical="center", wrap_text=True)
            sheet.write(1, item, border=_BORDER, font=_font(color="5A6967"), alignment=side)
            sheet.write(2, name, border=_BORDER, alignment=side)
            cell = sheet.write(3, BLANK if total is None else float(total) if total % 1 else int(total),
                               border=_BORDER, alignment=_VALUE_SIDE)
            if total is not None:
                cell.number_format = "#,##0.00;(#,##0.00)" if total % 1 else "#,##0;(#,##0)"
            for i, n in enumerate(counts, start=4):
                sheet.write(i, n, border=_BORDER, alignment=_VALUE_SIDE, **({"fill": _AMBER} if i == 6 and n else {}))
            sheet.fit_height([item, name])
        if not rows:
            sheet.line("There are no amounts to add.")
        if not_picked:
            sheet.line(f"{_count(not_picked, 'field')} you didn't tick {'is' if not_picked == 1 else 'are'} not shown here.",
                       color="5A6967")


# ------------------------------------------------------------------------- comparison

def _write_compare(sheet: _Sheet, comparison: dict, choice: Choice):
    sheet.indented_from = 3
    sheet.ws.freeze_panes = "C2"
    sheet.line("Compared with last year", 16, bold=True)
    sheet.line(f"{_count(len(comparison['pairs']), 'K-1')} matched by partnership EIN and partner SSN or TIN. {CHECK_FIRST}")
    not_picked = 0
    for pair in comparison["pairs"]:
        sheet.row += 1
        sheet.line(pair["partner"] or "Partner name missing", bold=True, color=_ACCENT)
        sheet.line(pair["partnership"] or "Partnership name missing", color="5A6967")
        for note in pair["notes"]:
            sheet.line(note, bold=True, color="7A4B00")
        sheet.header(["On the form", "Field", f"Last year {pair['last_year']}".strip(),
                      f"This year {pair['year']}".strip(), "Change", "Note"], centered_from=3)
        sheet.ws.cell(sheet.row, 6).alignment = _STATUS_SIDE
        for row in pair["rows"]:
            if choice.show == "choose" and row["key"] not in choice.picked:
                not_picked += 1
                continue
            sheet.row += 1
            side = Alignment(vertical="center", wrap_text=True)
            sheet.write(1, row["item"], border=_BORDER, font=_font(color="5A6967"), alignment=side)
            sheet.write(2, row["name"], border=_BORDER, alignment=side)
            for i, name in enumerate(("last", "now"), start=3):
                sheet.value(i, row["key"], row[name], "")
            # The same signs as the two values beside it.
            numbers = [_number(row["key"], row[name], sheet.redact) for name in ("last", "now")]
            change = row["change"] and None not in numbers and Decimal(str(numbers[1])) - Decimal(str(numbers[0]))
            sheet.value(5, row["key"] if row["key"] != "capital_withdrawals" else "capital_ending",
                        str(change) if row["change"] and change is not False else "", "")
            sheet.write(6, row["note"], border=_BORDER, alignment=_STATUS_SIDE,
                        **({"fill": _AMBER} if row["note"] else {}))
            sheet.fit_height([row["item"], row["name"], row["last"], row["now"], row["change"], row["note"]])
    if not_picked:
        sheet.line(f"{_count(not_picked, 'row')} for fields you didn't tick {'is' if not_picked == 1 else 'are'} not shown here.",
                   color="5A6967")
    for title, rest in (("Only in this year's K-1s", comparison["only_now"]), ("Only in last year's file", comparison["only_last"])):
        if rest:
            sheet.row += 1
            sheet.line(title, bold=True, color=_ACCENT)
            sheet.header(["Year", "Partner", "Partnership", "Why it was not matched"])
            for k in rest:
                sheet.row += 1
                values = [k["year"], k["partner"] or "Partner name missing", k["partnership"], k["reason"]]
                for i, value in enumerate(values, start=1):
                    sheet.write(i, value, border=_BORDER, alignment=Alignment(wrap_text=True, vertical="top"))
                sheet.ws.merge_cells(start_row=sheet.row, end_row=sheet.row, start_column=4, end_column=6)
                sheet.fit_height(values)


def _summary_sheets(wb, results: list, choice: Choice, redact, comparison):
    """Totals when there is something to add up, Compare when last year is open."""
    if sum(not r.errors for r in results) > 1:
        _write_totals(_Sheet(wb.create_sheet("Totals"), redact, [12, 36, 20, 12, 12, 12]), results, choice)
    if comparison:
        _write_compare(_Sheet(wb.create_sheet("Compare"), redact, [12, 34, 22, 22, 18, 28], landscape=True),
                       comparison, choice)


def _file_label(result, names: dict) -> str:
    """The PDF's name as the user knows it, never the temporary path."""
    return names.get(result.source_file) or re.split(r"[\\/]", result.source_file)[-1]


# ------------------------------------------------------------------------ workbooks

def _empty_workbook() -> Workbook:
    wb = Workbook()
    wb.remove(wb.active)
    wb.properties.creator = "K-1 Extractor"
    wb.properties.title = "Schedule K-1 export"
    return wb


def build_workbook(results: list, layout: str = "tabs", choice: Choice = Choice(), names: dict = None,
                   overview: bool = True, batch: list = None, comparison: dict = None, last_year: list = (),
                   summary: bool = True) -> Workbook:
    """One workbook: layout "sheet" (K-1s side by side) or "tabs" (one tab for each).

    names: the name to show for each source_file.
    batch: every K-1 being exported, when this is one file of several. Its ID numbers
    are kept out of this file too.
    comparison, last_year: what compare() returned and last year's K-1s, if any.
    summary: with the Totals and Compare tabs."""
    names = names or {}
    redact = _Redactor([*(batch or results), *last_year], choice.left_out)
    no_ids = _Redactor(batch or results, ID_FIELDS)      # for tab names, always
    k1s, _ = _split(results)
    wb = _empty_workbook()
    # "History" is a name Excel keeps for itself.
    used = {"overview", "warnings", "k-1s", "history", "totals", "compare"}

    if layout == "sheet":
        across = min(len(k1s), K1S_ACROSS)
        widths = [12, 36, *([36] if across <= 1 else [23] * across)]
        _write_side_by_side(_Sheet(wb.create_sheet("K-1s"), redact, widths), k1s, choice)
    else:
        if overview:
            id_width = {key: [18] if key not in choice.left_out else [] for key in ID_FIELDS}
            first = _Sheet(wb.create_sheet("Overview"), redact, [
                28, *id_width["partner_ein"], 32, *id_width["partnership_ein"], 9, 10, 18, 10, 30], landscape=True)
        tabs = {}
        for k1 in k1s:
            fallback = re.sub(r"\.pdf$", "", _file_label(k1.result, names), flags=re.I)
            name = sanitize_sheet_name(no_ids.name(k1.result.partner_name)) or no_ids.name(fallback)
            sheet = _new_sheet(wb, name, used, redact, [12, 36, 28, 18])
            tabs[id(k1.result)] = sheet.ws.title
            _write_k1(sheet, k1, choice, names)
        if overview:
            _write_overview(first, results, tabs, choice, names)
    if summary:
        _summary_sheets(wb, results, choice, redact, comparison)
    _write_warnings(_Sheet(wb.create_sheet("Warnings"), redact, [30, 26, 36, 62], landscape=True), results, choice, names)
    return wb


_RESERVED_FILE_RE = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)", re.I)


def build_zip(results: list, choice: Choice = Choice(), names: dict = None, comparison: dict = None,
              last_year: list = ()) -> bytes:
    """One workbook for each PDF, and one with the totals and the comparison, in a zip file."""
    names = names or {}
    by_file = {}
    for result in results:
        by_file.setdefault(result.source_file, []).append(result)
    used, buffer = {"summary"}, io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for group in by_file.values():
            stem = re.sub(r"\.pdf$", "", _file_label(group[0], names), flags=re.I)
            stem = _Redactor(results, ID_FIELDS).name(stem)
            stem = _without_ids(re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", stem)) or "K-1"
            if _RESERVED_FILE_RE.fullmatch(stem):
                stem = f"K-1 {stem}"
            wb = build_workbook(group, "tabs", choice, names, overview=len(group) > 1,
                                batch=[*results, *last_year], summary=False)
            archive.writestr(f"{_unique(stem, used, 100)}.xlsx", workbook_bytes(wb))
        summary = _empty_workbook()
        _summary_sheets(summary, results, choice, _Redactor([*results, *last_year], choice.left_out), comparison)
        if summary.worksheets:
            archive.writestr("Summary.xlsx", workbook_bytes(summary))
    return buffer.getvalue()


def workbook_bytes(wb: Workbook) -> bytes:
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# --------------------------------------------------------------- CSV and print sheets

def _csv_text(text: str) -> str:
    """Text that no spreadsheet program takes for a formula."""
    text = ILLEGAL_CHARACTERS_RE.sub("", text)
    return f"'{text}" if text.lstrip()[:1] in tuple("=+-@\uff1d\uff0b\uff0d\uff20") or text[:1] in ("\t", "\r", "\n") else text


def _to_check(k1: _K1, choice: Choice) -> list:
    """[(field, message)] for one K-1, without what was left out."""
    found = []
    for note in k1.notes:
        key = note["field"]
        label = f"{form_item(key)} {field_name(key)}".strip() if key else \
            "Capital account" if note["group"] == "capital" else "Whole K-1"
        found.append((label, "This number needs a check against the PDF. It was left out of this file."
                      if key in choice.left_out else note["message"]))
    return found


def build_csv(results: list, choice: Choice = Choice(), names: dict = None) -> bytes:
    """One row for each K-1. A CSV can't hide columns, so it holds only the fields that
    show. UTF-8 with a mark at the start, which Excel needs to read accents."""
    names, redact = names or {}, _Redactor(results, choice.left_out)
    k1s, _ = _split(results)
    rows = [row for _, rows in _plan(k1s, choice) for row in rows if not row.hidden]
    column = {id(k.result): i for i, k in enumerate(k1s)}
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(["File", "Form", "Status", *(f"{row.item} {row.name}".strip() for row in rows), "What to check"])

    def value(row, text):
        number = _number(row.key, text, redact)
        if number is not None:
            return number
        return _csv_text(text if row.key in ID_FIELDS else redact(text))

    for r in results:
        label = _csv_text(redact(_file_label(r, names)))
        if r.errors:
            writer.writerow([label, r.form, _not_read(r), *[""] * len(rows), problem_text(r.errors[0])])
            continue
        k1 = k1s[column[id(r)]]
        checks = " | ".join(f"{field}: {message}" for field, message in _to_check(k1, choice))
        writer.writerow([label, r.form, k1.status, *(value(row, row.cells[column[id(r)]][0]) for row in rows),
                         _csv_text(redact(checks))])
    return buffer.getvalue().encode("utf-8-sig")


def review_sheets(results: list, as_read: list, choice: Choice, names: dict) -> list:
    """What the printed review sheets show, one dict for each K-1, as plain text.
    as_read: for each result its fields as they were read from the PDF."""
    redact, sheets = _Redactor(results, choice.left_out), []
    for r, original in zip(results, as_read, strict=True):
        sheet = {"title": _not_read(r), "form": _form_line(r), "file": redact(_file_label(r, names)), "problem": problem_text(r.errors[0]) if r.errors else ""}
        if not r.errors:
            k1 = _K1(r, review_notes(r.warnings, r.fields))
            sections = []
            for title, rows in _plan([k1], choice):
                shown = []
                for row in (row for row in rows if not row.hidden):
                    (text, status), was = row.cells[0], original.get(row.key)
                    was = was.value if isinstance(was, FieldValue) else ""
                    keep = row.key in ID_FIELDS
                    shown.append({"item": row.item, "name": row.name, "status": status,
                                  "value": text if keep else redact(text),
                                  "was": "" if status != CORRECTED else was if keep else redact(was)})
                if shown:
                    sections.append({"title": title, "rows": shown})
            sheet |= {"partner": redact(k1.title), "partnership": redact(r.partnership_name), "status": k1.status,
                      "sections": sections,
                      "checks": [(field, redact(message)) for field, message in _to_check(k1, choice)]}
        sheets.append(sheet)
    return sheets
