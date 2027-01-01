from extractor.other_items import find_tax_year

_VENDOR_SIGNATURES = {
    "drake": ["Drake Software", "Drake Tax"],
    "ultratax": ["UltraTax CS", "UltraTax"],
    "proconnect": ["ProConnect", "Intuit ProConnect"],
    "lacerte": ["Lacerte", "Intuit Lacerte"],
    "gosystem": ["GoSystem Tax RS", "Thomson Reuters GoSystem"],
}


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
    """Return the form's own 4-digit tax year, or 'unknown'."""
    return find_tax_year(words)[0] or "unknown"
