import re

_VENDOR_SIGNATURES = {
    "drake": ["Drake Software", "Drake Tax"],
    "ultratax": ["UltraTax CS", "UltraTax"],
    "proconnect": ["ProConnect", "Intuit ProConnect"],
    "lacerte": ["Lacerte", "Intuit Lacerte"],
    "gosystem": ["GoSystem Tax RS", "Thomson Reuters GoSystem"],
}

_TAX_YEAR_RE = re.compile(r"\b(20\d{2})\b")


def _words_to_text(words: list) -> str:
    return " ".join(w["text"] for w in words)


def detect_vendor(words: list) -> str:
    """Return vendor slug detected from word list, or 'generic'."""
    text = _words_to_text(words)
    for vendor, signatures in _VENDOR_SIGNATURES.items():
        if any(sig in text for sig in signatures):
            return vendor
    return "generic"


def detect_tax_year(words: list) -> str:
    """Return 4-digit tax year string detected from word list, or 'unknown'."""
    text = _words_to_text(words)
    match = _TAX_YEAR_RE.search(text)
    return match.group(1) if match else "unknown"
