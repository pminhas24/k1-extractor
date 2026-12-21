import os
import re

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import PatternFill, Font, Alignment
from extractor.models import FieldValue, MultiCodeField
from extractor.field_map import FIELD_MAP, SECTIONS_ORDER

_INVALID_SHEET_RE = re.compile(r"[\\/:?*\[\]]")


def sanitize_sheet_name(name: str) -> str:
    """Strip Excel-invalid characters and truncate to 31 characters."""
    return _INVALID_SHEET_RE.sub("", ILLEGAL_CHARACTERS_RE.sub("", name))[:31]


def _append(ws, row: list) -> None:
    """Append a row in which text always stays text.

    Values and filenames come from other people's PDFs. openpyxl would store
    "=..." as a live formula, and refuses control characters outright."""
    ws.append([ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v for v in row])
    for cell in ws[ws.max_row]:
        if isinstance(cell.value, str) and cell.value:
            cell.data_type = "s"
            cell.quotePrefix = cell.value.startswith("=")


_AMBER = PatternFill("solid", fgColor="FFD966")
_GREEN = PatternFill("solid", fgColor="C6EFCE")
_RED   = PatternFill("solid", fgColor="FFC7CE")
_HEADER_FONT = Font(bold=True)

_ALL_FIELD_KEYS = list(FIELD_MAP.keys())

# Fix 1: these 4 identity fields are already present in the hardcoded first-5 columns
# of the Analysis sheet; skipping them prevents duplicate headers and data columns.
_ANALYSIS_SKIP_KEYS = frozenset({"partnership_name", "partnership_ein", "partner_name", "partner_ein"})
_ANALYSIS_FIELD_KEYS = [k for k in _ALL_FIELD_KEYS if k not in _ANALYSIS_SKIP_KEYS]


# Identifiers, names and the Schedule K-3 checkbox are text even when they look
# like numbers; every other field holds a dollar amount.
_TEXT_FIELD_KEYS = _ANALYSIS_SKIP_KEYS | {"partner_type", "entity_type", "box_16"}

# Dollar amounts as printed or typed: 12000, 1,234.56, $1,234, -250, (1,234).
_AMOUNT_RE = re.compile(r"\$?(\()?\$?(-)?\$?((?:\d{1,3}(?:,\d{3})+|\d+)(\.\d{1,2})?)(\))?")


def _write_amount(cell, text: str) -> None:
    """Turn an amount cell into a real number; parentheses and a minus are
    negative. Anything that isn't clearly one amount stays as typed."""
    match = _AMOUNT_RE.fullmatch(text.strip())
    if not match:
        return
    opening, minus, digits, cents, closing = match.groups()
    if bool(opening) != bool(closing) or (opening and minus):
        return
    digits = digits.replace(",", "")
    number = float(digits) if cents else int(digits)
    cell.value = -number if opening or minus else number
    cell.number_format = "#,##0.00;(#,##0.00)" if cents else "#,##0;(#,##0)"


def _field_display(field_val) -> str:
    if isinstance(field_val, list):
        return "; ".join(f"{mc.code}={mc.value}" for mc in field_val)
    if isinstance(field_val, FieldValue):
        return field_val.value if field_val.value else "—"
    return "—"


def _field_confidence(field_val) -> str:
    if isinstance(field_val, list):
        return "high" if field_val else "not_found"
    if isinstance(field_val, FieldValue):
        return field_val.confidence
    return "not_found"


# Human-readable confidence labels for the partner sheets' Confidence column.
_CONFIDENCE_LABELS = {
    "high": "High",
    "low": "Low (check)",
    "not_found": "Not found",
    "not_calibrated": "Not calibrated",
}


def _confidence_label(field_val) -> str:
    """Label for one FieldValue or MultiCodeField (None when the field is missing)."""
    if field_val is None:
        return _CONFIDENCE_LABELS["not_found"]
    if field_val.corrected:
        return "Corrected by hand"
    return _CONFIDENCE_LABELS.get(field_val.confidence, field_val.confidence)


def _needs_check(field_val) -> bool:
    """Low confidence and not yet corrected by a person: shown amber."""
    return field_val is not None and field_val.confidence == "low" and not field_val.corrected


def _build_analysis_sheet(ws, results):
    # Fix 1: only include identity columns once (hardcoded first 5);
    # skip those same fields from the FIELD_MAP loop.
    headers = (
        ["Partner Name", "Partner EIN", "Partnership Name", "Partnership EIN", "Tax Year"]
        + [FIELD_MAP[k]["display_name"] for k in _ANALYSIS_FIELD_KEYS]
    )
    _append(ws, headers)
    for cell in ws[1]:
        cell.font = _HEADER_FONT

    for result in results:
        row = [
            result.partner_name,
            result.partner_ein,
            result.partnership_name,
            result.partnership_ein,
            result.tax_year,
        ]
        for key in _ANALYSIS_FIELD_KEYS:
            fv = result.fields.get(key)
            row.append(_field_display(fv))
        _append(ws, row)

        row_idx = ws.max_row
        first_field_col = len(row) - len(_ANALYSIS_FIELD_KEYS) + 1
        for col, key in enumerate(_ANALYSIS_FIELD_KEYS, start=first_field_col):
            fv = result.fields.get(key)
            # A multi-code box joins its codes in one cell ("Z=12,000; AH=3,500"), so it stays text.
            if key not in _TEXT_FIELD_KEYS and isinstance(fv, FieldValue):
                _write_amount(ws.cell(row=row_idx, column=col), fv.value)
        fill = _GREEN if not result.warnings and not result.errors else (
            _RED if result.errors else _AMBER
        )
        for cell in ws[row_idx]:
            cell.fill = fill


def _build_summary_sheet(ws, results, calibrated: bool = True):
    # Fix 4: show a note row when running without a calibration file.
    if not calibrated:
        ws.merge_cells("A1:F1")
        note_cell = ws["A1"]
        note_cell.value = (
            "Not calibrated: there is no calibration file for this tax year, so "
            "extracted values were not position-checked and are labelled "
            "\"Not calibrated\". Run calibrate.py for validated confidence scoring."
        )
        note_cell.font = Font(italic=True, color="595959")
        note_cell.alignment = Alignment(wrap_text=True)
        ws.row_dimensions[1].height = 30

    _append(ws, ["Partner Name", "Partner EIN", "Partnership Name", "Tax Year", "Warnings", "Errors"])
    header_row = ws.max_row
    for cell in ws[header_row]:
        cell.font = _HEADER_FONT

    for result in results:
        row = [
            result.partner_name,
            result.partner_ein,
            result.partnership_name,
            result.tax_year,
            len(result.warnings),
            len(result.errors),
        ]
        _append(ws, row)
        row_idx = ws.max_row
        fill = _GREEN if not result.warnings and not result.errors else (
            _RED if result.errors else _AMBER
        )
        for cell in ws[row_idx]:
            cell.fill = fill


def _build_partner_sheet(ws, result):
    _append(ws, ["Field", "Value", "Confidence"])
    for cell in ws[1]:
        cell.font = _HEADER_FONT

    for section in SECTIONS_ORDER:
        section_fields = [
            (key, defn) for key, defn in FIELD_MAP.items()
            if defn["section"] == section
        ]
        if not section_fields:
            continue

        _append(ws, [f"── {section} ──", "", ""])
        ws[ws.max_row][0].font = Font(bold=True)

        for key, defn in section_fields:
            fv = result.fields.get(key)
            if isinstance(fv, list):
                for mc in fv:
                    label = f"  {defn['display_name']} Code {mc.code}"
                    _append(ws, [label, mc.value, _confidence_label(mc)])
                    _write_amount(ws[ws.max_row][1], mc.value)
                    if _needs_check(mc):
                        ws[ws.max_row][1].fill = _AMBER
            else:
                display = _field_display(fv)
                _append(ws, [defn["display_name"], display, _confidence_label(fv)])
                if key not in _TEXT_FIELD_KEYS:
                    _write_amount(ws[ws.max_row][1], display)
                if _needs_check(fv):
                    ws[ws.max_row][1].fill = _AMBER


def _build_warnings_sheet(ws, results):
    _append(ws, ["Source File", "Field", "Issue"])
    for cell in ws[1]:
        cell.font = _HEADER_FONT

    for result in results:
        # Fix 3: show only the filename, not the full temp path.
        filename = os.path.basename(result.source_file)
        for warning in result.warnings:
            _append(ws, [filename, warning, ""])
        for error in result.errors:
            _append(ws, [filename, "ERROR", error])
            ws[ws.max_row][2].fill = _RED


def build_workbook(results: list) -> Workbook:
    """Build and return an openpyxl Workbook from a list of ExtractionResult objects."""
    wb = Workbook()
    wb.remove(wb.active)  # Remove default sheet

    calibrated = not results or all(getattr(r, "calibrated", True) for r in results)

    ws_analysis = wb.create_sheet("Analysis")
    _build_analysis_sheet(ws_analysis, results)

    ws_summary = wb.create_sheet("Summary")
    _build_summary_sheet(ws_summary, results, calibrated)

    seen_names = {}
    for result in results:
        raw = result.partner_name or os.path.basename(result.source_file)
        base_name = sanitize_sheet_name(raw)[:28]
        count = seen_names.get(base_name, 0)
        seen_names[base_name] = count + 1
        sheet_name = sanitize_sheet_name(base_name if count == 0 else f"{base_name} ({count})")
        ws_partner = wb.create_sheet(sheet_name)
        _build_partner_sheet(ws_partner, result)

    ws_warnings = wb.create_sheet("Warnings")
    _build_warnings_sheet(ws_warnings, results)

    return wb
