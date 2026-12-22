"""Without a calibration file (config/bounds_YYYY.json), no value has been
position-checked, so the extraction result labels it "not calibrated" instead of
"high" confidence. People are asked to check the values for every tax year.
"""
import io
import os

import pytest
from openpyxl import load_workbook

from calibrate import calibrate
from extractor.models import ExtractionResult, FieldValue, MultiCodeField
from extractor.orchestrator import extract_all_k1s, extract_k1
from tests.js_app import k1, needs_node, run_app, value
from tests.xl import find, reopen

PDF_DIR = os.path.join(os.path.dirname(__file__), "pdfs")


def _uncalibrated(path, tmp_path):
    return extract_k1(os.path.join(PDF_DIR, path), config_dir=str(tmp_path))


# ---------------------------------------------------------------- extraction

def test_found_values_are_not_calibrated_without_bounds(tmp_path):
    result = _uncalibrated("drake.pdf", tmp_path)
    assert result.calibrated is False
    assert result.fields["box_1"].value == "1,100"
    assert result.fields["box_1"].confidence == "not_calibrated"
    assert result.fields["partner_ein"].confidence == "not_calibrated"
    for mc in result.fields["box_20"]:
        assert mc.confidence == "not_calibrated"


def test_not_found_stays_not_found_without_bounds(tmp_path):
    result = _uncalibrated("drake.pdf", tmp_path)
    assert result.fields["box_12"].confidence == "not_found"


def test_no_value_claims_high_confidence_without_bounds(tmp_path):
    for result in extract_all_k1s(os.path.join(PDF_DIR, "multi_partner.pdf"),
                                  config_dir=str(tmp_path)):
        for fv in result.fields.values():
            items = fv if isinstance(fv, list) else [fv]
            assert all(item.confidence != "high" for item in items)


def test_calibrated_run_still_reports_high(tmp_path):
    import json
    bounds = calibrate(PDF_DIR, "2024")
    (tmp_path / "bounds_2024.json").write_text(json.dumps(bounds))
    result = extract_k1(os.path.join(PDF_DIR, "drake.pdf"), config_dir=str(tmp_path))
    assert result.calibrated is True
    assert result.fields["box_1"].confidence == "high"


# ---------------------------------------------------------------- Excel

def _result(calibrated, confidence):
    return ExtractionResult(
        source_file="/tmp/x/test.pdf", partner_name="Test Partner Alpha",
        partner_ein="000-11-2345", partnership_name="Test Partnership Alpha LLC",
        partnership_ein="00-1111111", tax_year="2024", vendor="generic",
        pages_used=[0],
        fields={
            "box_1": FieldValue(value="45,230", confidence=confidence),
            "box_20": [MultiCodeField(code="Z", value="12,000", confidence=confidence)],
        },
        warnings=[], errors=[], calibrated=calibrated,
    )


def _statuses(wb):
    ws = wb["Test Partner Alpha"]
    return [find(ws, label, column=4).value for label in ("Box 1", "Box 20 Z")]


@pytest.mark.parametrize("calibrated, confidence", [(False, "not_calibrated"), (True, "high")])
def test_excel_status_says_read_from_pdf_with_or_without_calibration(calibrated, confidence):
    wb = reopen([_result(calibrated, confidence)])
    assert _statuses(wb) == ["Read from PDF"] * 2
    text = " ".join(str(c.value) for ws in wb for row in ws.iter_rows() for c in row).lower()
    assert "calibrat" not in text and "verified" not in text and "confidence" not in text
    assert "please check these values against the pdf before using them." in text


# ---------------------------------------------------------------- app

@pytest.fixture
def client():
    from app import app as flask_app, _sessions
    flask_app.config["TESTING"] = True
    _sessions.pop("test-session", None)
    with flask_app.test_client() as c:
        with c.session_transaction() as sess:
            sess["id"] = "test-session"
        yield c


def test_preview_carries_not_calibrated_and_export_stays_plain(client):
    from app import _sessions, _result_to_dict
    _sessions["test-session"] = {
        "uploads": {}, "status": {}, "corrections": {},
        "results": {"f1": _result_to_dict(_result(False, "not_calibrated"))},
    }
    rows = client.get("/preview").get_json()
    assert rows[0]["calibrated"] is False
    assert rows[0]["fields"]["box_1"]["confidence"] == "not_calibrated"

    wb = load_workbook(io.BytesIO(client.get("/export?layout=tabs").data))
    assert _statuses(wb) == ["Read from PDF"] * 2


@needs_node
@pytest.mark.parametrize("calibrated", [False, True])
@pytest.mark.parametrize("tax_year", ["2024", "2025", "unknown"])
def test_review_screen_always_asks_to_check_the_values(calibrated, tax_year):
    out = run_app(preview=[k1(calibrated=calibrated, tax_year=tax_year,
                              fields={"box_1": value("45,230", "not_calibrated")})])
    assert out["messages"]["check-banner"] == (
        "Please check these values against the PDF before using them.")
    assert "calibrat" not in (out["detailHtml"] + out["listHtml"]).lower()


def test_excel_labels_a_hand_corrected_value_as_corrected():
    result = _result(False, "not_calibrated")
    result.fields["box_1"] = FieldValue(value="46,000", confidence="not_calibrated",
                                        corrected=True)
    assert _statuses(reopen([result])) == ["Corrected by hand", "Read from PDF"]
