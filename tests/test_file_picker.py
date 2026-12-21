"""Which chosen files make it into the upload list."""
from tests.js_app import needs_node, run_app


@needs_node
def test_pdf_extension_is_matched_in_any_case():
    out = run_app(files=["a.pdf", "SCAN.PDF", "Mixed.Pdf", "notes.txt"])
    assert out["fileList"] == ["a.pdf", "SCAN.PDF", "Mixed.Pdf"]
