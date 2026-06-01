from unittest.mock import patch, MagicMock
from extractor.orchestrator import extract_k1
from extractor.models import ExtractionResult, FieldValue
from tests.conftest import make_word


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
def test_extract_k1_finds_box_1(mock_plumber):
    words = _make_header_words()
    mock_pdf = MagicMock()
    mock_pdf.pages = [_make_mock_page(words)]
    mock_plumber.open.return_value.__enter__.return_value = mock_pdf

    result = extract_k1("fake.pdf")

    assert "box_1" in result.fields
    assert result.fields["box_1"].value == "45,230"
    # Without a calibration file, confidence is "high" (Fix 4: skip noisy low_confidence warnings)
    assert result.fields["box_1"].confidence == "high"
    assert result.calibrated is False


@patch("extractor.orchestrator.pdfplumber")
def test_extract_k1_error_returns_result_with_error(mock_plumber):
    mock_plumber.open.side_effect = Exception("corrupt PDF")

    result = extract_k1("bad.pdf")

    assert isinstance(result, ExtractionResult)
    assert len(result.errors) > 0
    assert result.source_file == "bad.pdf"
