"""The "Save my work" file: one JSON file with the values, corrections, warnings and
reviewed marks. No PDFs, no page pictures, no paths of this computer.

It holds client data and is not encrypted. When one is opened it is untrusted input:
everything in it is checked against a fixed shape first, and either all of it is
taken over or none of it.
"""
import datetime
import json
import re
import uuid

from extractor.field_map import FIELD_MAP
from extractor.page_grouper import OTHER_FORMS
from version import VERSION

APP = "K-1 Extractor saved work"
FORMAT = 1
EXTENSION = ".k1work"
MAX_SIZE = 50 * 1024 * 1024
MAX_K1S = 2000
MAX_TEXT = 20000            # characters in one value or warning; /edit keeps to it too
MAX_CODE = 10               # characters in one letter code
MAX_LIST = 5000             # warnings, codes or undo steps of one K-1

FORMS = ("1065", "", *OTHER_FORMS)      # "" when it isn't known
FIELDS = (*FIELD_MAP, "tax_year")
IDENTITY = ("partner_name", "partner_ein", "partnership_name", "partnership_ein")
YEAR_RE = re.compile(r"(?:(?:19|20)[0-9]{2})?")
_CONFIDENCES = ("high", "low", "not_found", "not_calibrated")

# The only reading errors there are, by what the person is told. The raw text of
# an error can hold a path of this computer, so it never goes into the file.
_ERRORS = {"no_k1": "No K-1 pages found in PDF", "unreadable": "This PDF could not be read",
           **{f"form_{form}": f"Unsupported form: {form}" for form in OTHER_FORMS}}

NOT_OURS = "This is not a saved-work file of K-1 Extractor. Nothing was opened."
DAMAGED = "This saved-work file is damaged or was changed outside the app. Nothing was opened."
TOO_LARGE = "This file is too large to be saved work. Nothing was opened."
NEWER = "This saved-work file was made by a newer version of K-1 Extractor. Nothing was opened."


class BadFile(ValueError):
    """The file can't be opened. str() is what to tell the person."""


# --------------------------------------------------------------------- saving

def _plain_field(fv):
    if isinstance(fv, list):
        return [{"code": mc["code"], **_plain_field({k: v for k, v in mc.items() if k != "code"})} for mc in fv]
    return {"value": fv["value"], "confidence": fv["confidence"], "corrected": fv.get("corrected", False)}


def _plain_fields(fields: dict) -> dict:
    return {key: _plain_field(fv) for key, fv in fields.items() if key in FIELDS}


def dump(results: dict, labels: dict) -> bytes:
    """results: {id: K-1}, as in the session. labels: {upload id: the PDF's name}."""
    files, k1s = [], []
    for fid, k in results.items():
        upload = fid.split(":")[0]
        if upload not in files:
            files.append(upload)
        errors = k["errors"]
        k1s.append({
            "file": files.index(upload), "form": k.get("form", "1065"), "vendor": k["vendor"],
            "calibrated": k.get("calibrated", True), "reviewed": k.get("reviewed", False),
            "error": "" if not errors else next((e for e, text in _ERRORS.items() if text == errors[0]), "unreadable"),
            "fields": _plain_fields(k["fields"]) if not errors else {},
            "as_read": _plain_fields(k.get("as_read", k["fields"])) if not errors else {},
            "warnings": list(k["warnings"]),
            "history": [{"field": h["field"], "value": _plain_field(h["value"]), "warnings": list(h["warnings"])}
                        for h in k.get("history", [])],
        })
    return json.dumps({"app": APP, "format": FORMAT, "version": VERSION,
                       "saved": datetime.date.today().isoformat(),
                       "files": [labels.get(f, "K-1.pdf") for f in files], "k1s": k1s},
                      ensure_ascii=False, separators=(",", ":")).encode("utf-8")


# -------------------------------------------------------------------- opening

def _need(ok) -> None:
    if not ok:
        raise BadFile(DAMAGED)


def is_whole_text(value: str) -> bool:
    """False when it holds half a character, which no file can store."""
    return not any("\ud800" <= c <= "\udfff" for c in value)


def _text(value, longest: int = MAX_TEXT) -> str:
    _need(type(value) is str and len(value) <= longest)
    _need(is_whole_text(value))
    return value


def _flag(value) -> bool:
    _need(type(value) is bool)
    return value


def _shape(value, *keys) -> dict:
    """An object with exactly these keys."""
    _need(type(value) is dict and set(value) == set(keys))
    return value


def _list(value, longest: int = MAX_LIST) -> list:
    _need(type(value) is list and len(value) <= longest)
    return value


def _texts(value) -> list:
    return [_text(v) for v in _list(value)]


def _one_value(value, *more) -> dict:
    _shape(value, "value", "confidence", "corrected", *more)
    _need(value["confidence"] in _CONFIDENCES)
    return {"value": _text(value["value"]), "confidence": value["confidence"],
            "corrected": _flag(value["corrected"]), "page": 0, "box": None}


def _field(key: str, value):
    if type(value) is list:
        _need(FIELD_MAP.get(key, {}).get("multi_code"))
        codes = []
        for mc in _list(value):
            codes.append({"code": _text(mc.get("code") if type(mc) is dict else None, MAX_CODE), **_one_value(mc, "code")})
            _need(codes[-1]["code"].strip())
        return codes
    field = _one_value(value)
    if key == "tax_year":
        _need(YEAR_RE.fullmatch(field["value"]))
    return field


def _fields(value, empty: bool) -> dict:
    """Every field must be there: a missing one would look like an empty box."""
    _shape(value, *(() if empty else FIELDS))
    return {key: _field(key, value[key]) for key in value}


def _k1(value, files: int) -> dict:
    _shape(value, "file", "form", "vendor", "calibrated", "reviewed", "error", "fields", "as_read", "warnings", "history")
    _need(type(value["file"]) is int and 0 <= value["file"] < files)
    _need(type(value["form"]) is str and value["form"] in FORMS)
    error = value["error"]
    _need(type(error) is str and error in ("", *_ERRORS))
    _need(error == f"form_{value['form']}" if value["form"] in OTHER_FORMS else not error.startswith("form_"))
    fields = _fields(value["fields"], bool(error))
    history = []
    for step in _list(value["history"]):
        _shape(step, "field", "value", "warnings")
        _need(type(step["field"]) is str and step["field"] in fields)
        history.append({"field": step["field"], "value": _field(step["field"], step["value"]),
                        "warnings": _texts(step["warnings"])})
    reviewed = _flag(value["reviewed"])
    _need(not (error and reviewed))
    return {
        "file": value["file"], "form": value["form"], "vendor": _text(value["vendor"], 50),
        "calibrated": _flag(value["calibrated"]), "reviewed": reviewed,
        "errors": [_ERRORS[error]] if error else [], "warnings": _texts(value["warnings"]), "history": history,
        "fields": fields, "as_read": _fields(value["as_read"], bool(error)),
        **{key: fields[key]["value"] if fields else "" for key in IDENTITY},
        "tax_year": fields and fields["tax_year"]["value"] or "unknown",
        "form_page": 0, "pages_used": [],
    }


def _no_repeats(pairs: list) -> dict:
    found = dict(pairs)
    _need(len(found) == len(pairs))
    return found


def _refuse(_):
    raise BadFile(DAMAGED)


def load(content: bytes) -> tuple:
    """({upload id: PDF name}, {id: K-1}) with new ids. Raises BadFile."""
    if len(content) > MAX_SIZE:
        raise BadFile(TOO_LARGE)
    try:
        data = json.loads(content.decode("utf-8"), object_pairs_hook=_no_repeats, parse_constant=_refuse)
    except BadFile:
        raise
    except (ValueError, RecursionError):
        raise BadFile(NOT_OURS) from None
    if type(data) is not dict or data.get("app") != APP:
        raise BadFile(NOT_OURS)
    if type(data.get("format")) is int and data["format"] > FORMAT:
        raise BadFile(NEWER)
    _need(type(data.get("format")) is int and data["format"] == FORMAT)
    _shape(data, "app", "format", "version", "saved", "files", "k1s")
    _text(data["version"], 50), _text(data["saved"], 50)
    names = [_text(name, 1000) for name in _list(data["files"], MAX_K1S)]
    k1s = [_k1(k, len(names)) for k in _list(data["k1s"], MAX_K1S)]
    _need(k1s and {k["file"] for k in k1s} == set(range(len(names))))

    uploads = [str(uuid.uuid4()) for _ in names]
    own_k1s = [[] for _ in names]
    for k in k1s:
        own_k1s[k.pop("file")].append(k)
    results = {}
    for upload, own in zip(uploads, own_k1s, strict=True):
        for i, k in enumerate(own):
            k["source_file"] = f"saved:{upload}"      # no path: there is no PDF
            results[upload if len(own) == 1 else f"{upload}:{i + 1}"] = k
    return dict(zip(uploads, names)), results
