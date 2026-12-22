"""Reading an export back the way a person would: by the label on the form."""
import io

from openpyxl import load_workbook

from excel.workbook_builder import Choice, build_workbook, workbook_bytes


def reopen(results, layout="tabs", choice=Choice(), **kw):
    """Build, save and open again, so tests see what is really in the file."""
    return load_workbook(io.BytesIO(workbook_bytes(build_workbook(results, layout, choice, **kw))))


def find(ws, label, column=3, nth=0):
    """The value cell of the row for "Box 20 Z", or "Tax year" for a row with no box number."""
    rows = [r for r in ws.iter_rows() if label in ((r[0].value, r[1].value) if not r[0].value else (r[0].value,))]
    return rows[nth][column - 1]


def labels(ws, hidden=None):
    """Row labels in order; hidden=True or False keeps only those rows."""
    return [r[0].value or r[1].value for r in ws.iter_rows()
            if hidden is None or bool(ws.row_dimensions[r[0].row].hidden) == hidden]


def table(ws, first="File"):
    """The rows under a table's header, as lists of values."""
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    at = next(i for i, r in enumerate(rows) if r[0] == first)
    return [r for r in rows[at + 1:] if any(v is not None for v in r[1:])]


def is_amber(cell):
    return cell.fill.fgColor.rgb.endswith("FFE3A3")
