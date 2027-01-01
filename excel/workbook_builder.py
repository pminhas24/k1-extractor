"""The Excel export: one sheet, one workbook with a tab per K-1, or one file per PDF.

Rows and their visibility are planned once (_plan), so the workbook and the counts
shown on the Export screen always agree.
"""
import io
import math
import re
import zipfile
from dataclasses import dataclass, field

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.worksheet.pagebreak import Break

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
        number = None if key in TEXT_FIELDS or self.redact.is_known(text) else (
            _percent(text) if key in PERCENT_FIELDS else _amount(text))
        if key == "capital_withdrawals" and number is not None:
            number = -abs(number)      # money out, whichever way the PDF prints it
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


def _write_side_by_side(sheet: _Sheet, k1s: list, choice: Choice):
    ws = sheet.ws
    sheet.indented_from = 3
    sheet.line("Schedule K-1 values", 16, bold=True)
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
    sheet.line(f"From {_file_label(k1.result, names)}", color="5A6967")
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
              "Tax year", "Status", "To check", "File"]
    rows = []
    for r in results:
        k1 = _K1(r, review_notes(r.warnings, r.fields))
        rows.append([
            k1.title if not r.errors else "Could not be read",
            *([_value(r, "partner_ein").value] if ids["partner_ein"] else []), r.partnership_name,
            *([_value(r, "partnership_ein").value] if ids["partnership_ein"] else []),
            _value(r, "tax_year").value, CHECK if r.errors else k1.status, len(k1.notes) + len(r.errors),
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


def _file_label(result, names: dict) -> str:
    """The PDF's name as the user knows it, never the temporary path."""
    return names.get(result.source_file) or re.split(r"[\\/]", result.source_file)[-1]


# ------------------------------------------------------------------------ workbooks

def build_workbook(results: list, layout: str = "tabs", choice: Choice = Choice(), names: dict = None,
                   overview: bool = True, batch: list = None) -> Workbook:
    """One workbook: layout "sheet" (K-1s side by side) or "tabs" (one tab for each).

    names: the name to show for each source_file.
    batch: every K-1 being exported, when this is one file of several. Its ID numbers
    are kept out of this file too."""
    names = names or {}
    redact = _Redactor(batch or results, choice.left_out)
    no_ids = _Redactor(batch or results, ID_FIELDS)      # for tab names, always
    k1s, _ = _split(results)
    wb = Workbook()
    wb.remove(wb.active)
    wb.properties.creator = "K-1 Extractor"
    wb.properties.title = "Schedule K-1 export"
    # "History" is a name Excel keeps for itself.
    used = {"overview", "warnings", "k-1s", "history"}

    if layout == "sheet":
        across = min(len(k1s), K1S_ACROSS)
        widths = [12, 36, *([36] if across <= 1 else [23] * across)]
        _write_side_by_side(_Sheet(wb.create_sheet("K-1s"), redact, widths), k1s, choice)
    else:
        if overview:
            id_width = {key: [18] if key not in choice.left_out else [] for key in ID_FIELDS}
            first = _Sheet(wb.create_sheet("Overview"), redact, [
                28, *id_width["partner_ein"], 32, *id_width["partnership_ein"], 10, 18, 10, 30], landscape=True)
        tabs = {}
        for k1 in k1s:
            fallback = re.sub(r"\.pdf$", "", _file_label(k1.result, names), flags=re.I)
            name = sanitize_sheet_name(no_ids.name(k1.result.partner_name)) or no_ids.name(fallback)
            sheet = _new_sheet(wb, name, used, redact, [12, 36, 28, 18])
            tabs[id(k1.result)] = sheet.ws.title
            _write_k1(sheet, k1, choice, names)
        if overview:
            _write_overview(first, results, tabs, choice, names)
    _write_warnings(_Sheet(wb.create_sheet("Warnings"), redact, [30, 26, 36, 62], landscape=True), results, choice, names)
    return wb


_RESERVED_FILE_RE = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)", re.I)


def build_zip(results: list, choice: Choice = Choice(), names: dict = None) -> bytes:
    """One workbook for each PDF, together in a zip file."""
    names = names or {}
    by_file = {}
    for result in results:
        by_file.setdefault(result.source_file, []).append(result)
    used, buffer = set(), io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for group in by_file.values():
            stem = re.sub(r"\.pdf$", "", _file_label(group[0], names), flags=re.I)
            stem = _Redactor(results, ID_FIELDS).name(stem)
            stem = _without_ids(re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", stem)) or "K-1"
            if _RESERVED_FILE_RE.fullmatch(stem):
                stem = f"K-1 {stem}"
            wb = build_workbook(group, "tabs", choice, names, overview=len(group) > 1, batch=results)
            archive.writestr(f"{_unique(stem, used, 100)}.xlsx", workbook_bytes(wb))
    return buffer.getvalue()


def workbook_bytes(wb: Workbook) -> bytes:
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
