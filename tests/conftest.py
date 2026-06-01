import pytest


def make_word(text, x0, top, x1=None, bottom=None):
    """Build a pdfplumber-style word dict."""
    if x1 is None:
        x1 = x0 + len(text) * 6
    if bottom is None:
        bottom = top + 12
    return {
        "text": text,
        "x0": float(x0),
        "top": float(top),
        "x1": float(x1),
        "bottom": float(bottom),
        "doctop": float(top),
        "upright": True,
        "direction": 1,
    }


@pytest.fixture
def k1_header_words():
    """Words representing the top of a standard K-1 page 1 (Schedule K-1 + Form 1065 + year)."""
    return [
        make_word("Schedule", 36, 28),
        make_word("K-1", 90, 28),
        make_word("(Form", 120, 28),
        make_word("1065)", 155, 28),
        make_word("2024", 300, 28),
        make_word("Department", 36, 42),
        make_word("of", 102, 42),
        make_word("the", 115, 42),
        make_word("Treasury", 130, 42),
    ]


@pytest.fixture
def k1_box1_words():
    """Words for a page containing Box 1 label + value."""
    return [
        make_word("Ordinary", 36, 145),
        make_word("business", 84, 145),
        make_word("income", 132, 145),
        make_word("(loss)", 175, 145),
        make_word("45,230", 420, 145),
    ]


@pytest.fixture
def continuation_page_words():
    """Words for a continuation/supplemental page (no K-1 header)."""
    return [
        make_word("Statement", 36, 28),
        make_word("A", 100, 28),
        make_word("QBI", 36, 50),
        make_word("Pass-Through", 70, 50),
        make_word("Entity", 140, 50),
        make_word("Reporting", 175, 50),
        make_word("Z", 36, 70),
        make_word("12,000", 420, 70),
    ]


@pytest.fixture
def drake_header_words():
    """Words that include Drake-specific vendor fingerprint."""
    return [
        make_word("Drake", 36, 720),
        make_word("Software", 75, 720),
        make_word("2024", 200, 720),
    ]


@pytest.fixture
def ultratax_header_words():
    """Words that include UltraTax-specific vendor fingerprint."""
    return [
        make_word("UltraTax", 36, 720),
        make_word("CS", 100, 720),
    ]
