from extractor.models import FieldValue, MultiCodeField, ExtractionResult


def test_field_value_defaults():
    fv = FieldValue(value="45,230", confidence="high")
    assert fv.corrected is False
    assert fv.page == 0


def test_field_value_corrected():
    fv = FieldValue(value="45,230", confidence="high", corrected=True)
    assert fv.corrected is True


def test_multi_code_field():
    mcf = MultiCodeField(code="Z", value="12,000", confidence="high")
    assert mcf.code == "Z"
    assert mcf.page == 0


def test_extraction_result_has_warnings_and_errors():
    result = ExtractionResult(
        source_file="test.pdf",
        partner_name="John Smith",
        partner_ein="12-3456789",
        partnership_name="ABC Partners LLC",
        partnership_ein="98-7654321",
        tax_year="2024",
        vendor="drake",
        pages_used=[1, 2],
        fields={},
        warnings=["low confidence: box_1"],
        errors=[],
    )
    assert result.partner_name == "John Smith"
    assert len(result.warnings) == 1
    assert result.errors == []


def test_extraction_result_field_count():
    result = ExtractionResult(
        source_file="test.pdf",
        partner_name="John Smith",
        partner_ein="",
        partnership_name="",
        partnership_ein="",
        tax_year="2024",
        vendor="unknown",
        pages_used=[1],
        fields={"box_1": FieldValue("45,230", "high")},
        warnings=[],
        errors=[],
    )
    assert "box_1" in result.fields
