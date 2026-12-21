import json
import os
from unittest.mock import patch, MagicMock

from extractor.orchestrator import extract_k1
from extractor.models import ExtractionResult, FieldValue
from tests.conftest import make_word
from calibrate import calibrate

PDF_DIR = os.path.join(os.path.dirname(__file__), "pdfs")


def _make_mock_page(words):
    page = MagicMock()
    page.extract_words.return_value = words
    return page


def _make_header_words():
    return [
        make_word("Schedule", 36, 28), make_word("K-1", 90, 28),
        make_word("Form", 120, 28), make_word("1065)", 155, 28),
        make_word("2024", 300, 28),
        make_word("Ordinary", 36, 145), make_word("business", 84, 145),
        make_word("income", 132, 145), make_word("(loss)", 175, 145),
        make_word("45,230", 420, 145),
    ]


@patch("extractor.orchestrator.pdfplumber")
def test_extract_k1_returns_extraction_result(mock_plumber):
    words = _make_header_words()
    mock_pdf = MagicMock()
    mock_pdf.pages = [_make_mock_page(words)]
    mock_plumber.open.return_value.__enter__.return_value = mock_pdf

    result = extract_k1("fake.pdf")

    assert isinstance(result, ExtractionResult)
    assert result.source_file == "fake.pdf"
    assert result.tax_year == "2024"


@patch("extractor.orchestrator.pdfplumber")
def test_extract_k1_finds_box_1(mock_plumber, tmp_path):
    words = _make_header_words()
    mock_pdf = MagicMock()
    mock_pdf.pages = [_make_mock_page(words)]
    mock_plumber.open.return_value.__enter__.return_value = mock_pdf

    # Isolated, guaranteed-empty config_dir: this test asserts the no-calibration
    # default and must not be coupled to whatever (gitignored) bounds file a real
    # deployment may have generated at the default "config" path.
    result = extract_k1("fake.pdf", config_dir=str(tmp_path))

    assert "box_1" in result.fields
    assert result.fields["box_1"].value == "45,230"
    # Without a calibration file nothing was position-checked, so the value is
    # labelled "not_calibrated" rather than claiming "high" confidence.
    assert result.fields["box_1"].confidence == "not_calibrated"
    assert result.calibrated is False


def test_extract_k1_uses_real_calibration_from_fixtures(tmp_path):
    """calibrate.py run against the real synthetic fixtures produces bounds that,
    when loaded, mark a correctly-positioned field 'high' via real coordinate
    validation (not the no-calibration default path)."""
    bounds = calibrate(PDF_DIR, "2024")
    (tmp_path / "bounds_2024.json").write_text(json.dumps(bounds))

    result = extract_k1(os.path.join(PDF_DIR, "drake.pdf"), config_dir=str(tmp_path))

    assert result.calibrated is True
    assert result.fields["box_1"].confidence == "high"


def test_extract_k1_flags_low_confidence_when_bounds_dont_match(tmp_path):
    """If calibration data says a field's label should be somewhere it isn't
    (e.g. calibrated against a different layout), confidence drops to 'low' and
    a warning is recorded -- proving confidence is actually derived from the
    calibration data rather than hardcoded high."""
    bounds = calibrate(PDF_DIR, "2024")
    bounds["fields"]["box_1"] = {"page": 1, "x_min": 0, "x_max": 10, "y_min": 0, "y_max": 10}
    (tmp_path / "bounds_2024.json").write_text(json.dumps(bounds))

    result = extract_k1(os.path.join(PDF_DIR, "drake.pdf"), config_dir=str(tmp_path))

    assert result.calibrated is True
    assert result.fields["box_1"].confidence == "low"
    assert "low_confidence: box_1" in result.warnings


@patch("extractor.orchestrator.pdfplumber")
def test_extract_k1_warns_when_entity_type_not_found(mock_plumber, tmp_path):
    """Regression: a K-1 missing Item I1 (entity type) used to report 0 warnings,
    making a silently-failed extraction look identical to a correct one."""
    words = _make_header_words()  # no "I1 What type of entity is this partner" label present
    mock_pdf = MagicMock()
    mock_pdf.pages = [_make_mock_page(words)]
    mock_plumber.open.return_value.__enter__.return_value = mock_pdf

    result = extract_k1("fake.pdf", config_dir=str(tmp_path))

    assert result.fields["entity_type"].confidence == "not_found"
    assert "not_found: entity_type (expected on every K-1)" in result.warnings


@patch("extractor.orchestrator.pdfplumber")
def test_extract_k1_error_returns_result_with_error(mock_plumber):
    mock_plumber.open.side_effect = Exception("corrupt PDF")

    result = extract_k1("bad.pdf")

    assert isinstance(result, ExtractionResult)
    assert len(result.errors) > 0
    assert result.source_file == "bad.pdf"
