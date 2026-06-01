from extractor.fingerprint import detect_vendor, detect_tax_year


def test_detects_drake(drake_header_words):
    assert detect_vendor(drake_header_words) == "drake"


def test_detects_ultratax(ultratax_header_words):
    assert detect_vendor(ultratax_header_words) == "ultratax"


def test_unknown_vendor_returns_generic(k1_header_words):
    assert detect_vendor(k1_header_words) == "generic"


def test_detects_2024_tax_year(k1_header_words):
    assert detect_tax_year(k1_header_words) == "2024"


def test_no_year_returns_unknown():
    words = [{"text": "Schedule", "x0": 36, "top": 28, "x1": 90, "bottom": 40,
              "doctop": 28, "upright": True, "direction": 1}]
    assert detect_tax_year(words) == "unknown"
