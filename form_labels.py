"""What people see: form names, groups and plain-English warnings.

The extractor speaks in field keys ("box_14", "low_confidence: box_1"). Nothing in
that form may reach the screens, so everything shown to a person comes from here.
"""
from extractor.field_map import FIELD_MAP

# Where each identity item is printed on Schedule K-1, and what to call it.
_ITEMS = {
    "partnership_ein": ("Item A", "Partnership's EIN"),
    "partnership_name": ("Item B", "Partnership's name"),
    "tax_year": ("", "Tax year"),
    "partner_ein": ("Item E", "Partner's SSN or TIN"),
    "partner_name": ("Item F", "Partner's name"),
    "partner_type": ("Item G", "General or limited partner"),
    "entity_type": ("Item I1", "Type of entity"),
    "final_k1": ("Top of form", "Final K-1"),
    "amended_k1": ("Top of form", "Amended K-1"),
}

_DEDUCTIONS_AND_OTHER = tuple(f"box_{n}" for n in range(12, 22))

# (id, title, field keys) in the order of the Review screen.
GROUPS = [
    ("partnership", "Partnership", ["partnership_ein", "partnership_name", "tax_year", "final_k1", "amended_k1"]),
    ("partner", "Partner", ["partner_name", "partner_ein", "partner_type", "entity_type"]),
    ("income", "Income", [k for k in FIELD_MAP
                          if k.startswith("box_") and k not in _DEDUCTIONS_AND_OTHER]),
    ("deductions", "Deductions and other", list(_DEDUCTIONS_AND_OTHER)),
    ("shares", "Share of profit, loss and capital", [k for k in FIELD_MAP if k.startswith("item_j_")]),
    ("capital", "Capital account", [k for k in FIELD_MAP if k.startswith("capital_")]),
    ("liabilities", "Liabilities", [k for k in FIELD_MAP if k.startswith("liability_")]),
    ("built_in", "Built-in gain or loss", ["item_m", "item_n_beginning", "item_n_ending"]),
]

TEXT_FIELDS = frozenset(_ITEMS) | {"box_16", "item_m"}
PERCENT_FIELDS = frozenset(k for k in FIELD_MAP if k.startswith("item_j_"))
_KNOWN = frozenset(FIELD_MAP) | {"tax_year"}


def form_item(key: str) -> str:
    """Where the field is on the form: "Box 14", "Item G", or "" for the tax year."""
    if key in _ITEMS:
        return _ITEMS[key][0]
    if key.startswith("box_"):
        return f"Box {key.removeprefix('box_')}"
    if key.startswith("item_"):
        return f"Item {key.split('_')[1].upper()}"
    return "Item L" if key.startswith("capital_") else "Item K1"


def field_name(key: str) -> str:
    """The field's name as the form words it: "Interest income"."""
    return _ITEMS[key][1] if key in _ITEMS else FIELD_MAP[key].get("name", FIELD_MAP[key]["label"])


def field_options() -> list:
    """Every field in display order, as the browser needs it."""
    return [{
        "key": key,
        "item": form_item(key),
        "name": field_name(key),
        "group": group,
        "text": key in TEXT_FIELDS,
        "multi": FIELD_MAP.get(key, {}).get("multi_code", False),
        "is_id": key in ("partner_ein", "partnership_ein"),
    } for group, _, keys in GROUPS for key in keys]


_CHECK_VALUE = "Check this value against the PDF."


_NOTHING_READ = ("Nothing could be read from this PDF. It may be a scanned picture or a different "
                 "form. This app can only read PDFs with selectable text.")


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def _note(warning: str) -> dict:
    """One extractor warning as {"field", "group", "message"}.

    field is None for a warning about the whole K-1 (group None) or a whole
    group (the capital account total)."""
    prefix, _, text = warning.partition(": ")
    if prefix == "low_confidence" and text in FIELD_MAP:
        return {"field": text, "group": None,
                "message": f"This was not in its usual place on the form. {_CHECK_VALUE}"}
    if prefix == "not_found":
        key = text.split(" ")[0]
        if key in FIELD_MAP:
            return {"field": key, "group": None,
                    "message": "Not found on the PDF, but every K-1 should have it. "
                               "Check the PDF and enter it by hand."}
    if prefix in _KNOWN:
        return {"field": prefix, "group": None, "message": _sentence(text)}
    if prefix == "capital_account":
        return {"field": None, "group": "capital", "message": _sentence(text)}
    if prefix in ("form_fields", "pages", "unplaced", "scan", "duplicate"):
        return {"field": None, "group": None, "message": _sentence(text)}
    return {"field": None, "group": None, "message": _sentence(warning)}


def review_notes(warnings: list, fields: dict) -> list:
    """Everything a person should check on one K-1, without repeats. Field values
    may be FieldValue/MultiCodeField objects or the same thing serialized.

    A field still marked "low" with no warning of its own gets a general one, so
    a flagged box always says why."""
    values = {key: [v if isinstance(v, dict) else vars(v) for v in (fv if isinstance(fv, list) else [fv])]
              for key, fv in fields.items()}
    notes = []
    if fields and not any(v["value"] for vs in values.values() for v in vs) and not any(
            w.startswith(("scan:", "pages:")) for w in warnings):
        # A scan or another document comes back as a K-1 with nothing in it.
        notes.append({"field": None, "group": None, "message": _NOTHING_READ})
    for warning in warnings:
        note = _note(warning)
        if note not in notes:
            notes.append(note)
    explained = {n["field"] for n in notes}
    for key, vs in values.items():
        if key in _KNOWN and key not in explained and any(
                v["confidence"] == "low" and not v.get("corrected") for v in vs):
            notes.append({"field": key, "group": None, "message": _CHECK_VALUE})
    return notes


def problem_text(error: str) -> str:
    """A reading error in plain words. The raw text can hold temp paths or code."""
    if error.startswith("No K-1 pages found"):
        return ("No K-1 was found in this PDF. It may be a scanned picture or a different "
                "form. This app can only read PDFs with selectable text.")
    if error.startswith("Unsupported form: "):
        return (f"This is a Schedule K-1 for Form {error.removeprefix('Unsupported form: ')}. This app only reads "
                f"Form 1065 K-1s, so nothing was read from it.")
    return ("This PDF could not be read. It may be damaged or password-protected. "
            "Open it in a PDF reader, save a new copy and try again.")
