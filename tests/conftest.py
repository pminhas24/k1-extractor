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


def make_line(text, x0, top):
    """make_word for each word of a line, one space apart."""
    words = []
    for token in text.split():
        words.append(make_word(token, x0, top))
        x0 += len(token) * 6 + 4
    return words


def form_top():
    """What makes a page the first page of a K-1: the title and its lettered items.
    For tests that then add only the labels they are about."""
    return [
        *make_line("Schedule K-1 (Form 1065) 2024 Final K-1", 36, 4),
        *make_line("A Partnership's employer identification number", 36, 24),
        *make_line("B Partnership's name, address, city, state, and ZIP code", 36, 44),
        *make_line("E Partner's SSN or TIN", 36, 64),
        *make_line("F Name, address, city, state, and ZIP code", 36, 80),
    ]


@pytest.fixture
def k1_header_words():
    """Words of a standard K-1 page 1: the title, the lettered items and a box. The
    title alone is not enough, because attachments print it too."""
    return [
        make_word("Schedule", 36, 28),
        make_word("K-1", 90, 28),
        make_word("(Form", 120, 28),
        make_word("1065)", 155, 28),
        make_word("2024", 300, 28),
        *make_line("Final K-1", 340, 28),
        make_word("Department", 36, 42),
        make_word("of", 102, 42),
        make_word("the", 115, 42),
        make_word("Treasury", 130, 42),
        *make_line("A Partnership's employer identification number", 36, 60),
        *make_line("B Partnership's name, address, city, state, and ZIP code", 36, 80),
        *make_line("E Partner's SSN or TIN", 36, 100),
        *make_line("F Name, address, city, state, and ZIP code", 36, 120),
        *make_line("1 Ordinary business income (loss)", 36, 145),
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
