"""Text from a PDF or a filename is data: never an Excel formula, never HTML."""
import io

import pytest
from openpyxl import load_workbook

from excel.workbook_builder import build_workbook
from extractor.models import ExtractionResult, FieldValue, MultiCodeField
from tests.js_app import k1, needs_node, run_app, value
from tests.xl import find

FORMULA = '=HYPERLINK("file:///x","Test Partner")'
HTML = '<img src=x onerror="steal()">'


def _export(layout="tabs", **kw):
    result = ExtractionResult(**{**dict(
        source_file="demo.pdf", partner_name="Test Partner Alpha", partner_ein="000-11-2345",
        partnership_name="Test Partnership Alpha LLC", partnership_ein="00-1111111",
        tax_year="2025", vendor="generic", pages_used=[0], fields={}, warnings=[], errors=[],
    ), **kw})
    buf = io.BytesIO()
    build_workbook([result], layout).save(buf)
    return load_workbook(io.BytesIO(buf.getvalue()))


@pytest.mark.parametrize("layout", ["sheet", "tabs"])
def test_text_starting_with_equals_is_never_a_formula(layout):
    wb = _export(
        layout,
        source_file="=1+1.pdf", partner_name=FORMULA, partner_ein="=2+2",
        partnership_name="=3+3", partnership_ein="=4+4", tax_year="=5+5",
        fields={
            "partner_name": FieldValue(FORMULA, "high"),
            "entity_type": FieldValue("=6+6", "high"),
            "box_1": FieldValue("=7+7", "high"),
            "box_20": [MultiCodeField("=8", "=9+9", "high")],
        },
        warnings=["=10+10"])
    cells = [c for ws in wb for row in ws.iter_rows() for c in row if c.value is not None]
    assert [c.coordinate for c in cells if c.data_type == "f"] == []
    texts = {c.value for c in cells}
    for expected in ("=1+1.pdf", FORMULA, "=2+2", "=3+3", "=4+4", "=5+5", "=6+6", "=7+7",
                     "=9+9", "=10+10"):
        assert expected in texts, expected
    # Excel's own "treat as text" mark, so editing the cell doesn't revive the formula.
    assert all(c.quotePrefix for c in cells if str(c.value).startswith("="))


def test_control_characters_do_not_break_the_export():
    wb = _export(partner_name="Test\x01 Partner", fields={"entity_type": FieldValue("LLC\x0b", "high")})
    assert find(wb["Test Partner"], "Item I1").value == "LLC"
    assert "Test Partner" in wb.sheetnames


@needs_node
def test_extracted_values_are_shown_as_text_not_html():
    out = run_app(preview=[k1(
        partner_name=HTML, partnership_name=HTML,
        notes=[("entity_type", HTML), (None, HTML), (None, "capital", HTML)],
        fields={"partner_name": value(HTML), "entity_type": value(HTML + " & 'co'"),
                "box_1": value(HTML), "box_20": [value(HTML, code="Z")]})])
    assert "<img" not in out["detailHtml"] + out["listHtml"]
    shown = {key: f["values"][0]["value"] for key, f in out["fields"].items() if f["values"]}
    assert shown["partner_name"] == shown["box_1"] == shown["box_20"] == HTML
    assert shown["entity_type"] == HTML + " & 'co'"
    assert out["fields"]["entity_type"]["notes"] == [HTML]


@needs_node
def test_file_names_are_shown_as_text_not_html():
    name = HTML + ".pdf"
    out = run_app(files=[name], preview=[k1(partner_name="", problems=["Unreadable"]), k1("f2")])
    for html in (out["fileListHtml"], out["progressHtml"], out["listHtml"], out["detailHtml"]):
        assert "<img" not in html and "&lt;img" in html
    assert name in out["messages"]["review-alert"]
