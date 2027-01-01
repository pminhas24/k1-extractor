"""Checks on one K-1 and between the K-1s of a batch. They only ever warn.

They are worked out from the values as they are now, each time they are shown or
exported, so a correction is taken into account at once. Warnings have the
extractor's "field_key: text" form and never contain an ID number.
"""
import re
from collections import Counter, defaultdict
from decimal import Decimal

from extractor.orchestrator import _amount_number

_CHECK = "Check the PDF."

# What can stand between the digits of an ID number: spaces, any kind of dash, . _ /
ID_GAP = r"[\s\-\u2010-\u2015\u2212_./]{0,3}"
ID_RE = re.compile(
    rf"(?<!\d)(?!\d{{5}}\s*[-\u2010-\u2015]\s*\d{{4}}(?!\d))"      # a ZIP+4 code is not an ID
    rf"(?:\d{{3}}{ID_GAP}\d{{2}}{ID_GAP}\d{{4}}|\d{{2}}{ID_GAP}\d{{7}})(?!\d)"
    rf"|(?<!\w)[Xx*#](?:{ID_GAP}[Xx*#]){{4,}}{ID_GAP}\d{{4}}(?!\d)")      # masked: XXX-XX-1234


def value_of(k1: dict, key: str) -> str:
    fv = k1["fields"].get(key)
    return str(fv["value"] or "").strip() if isinstance(fv, dict) else ""


def _unclear(k1: dict, key: str) -> bool:
    """Blank because the extractor wasn't sure. That already has its own warning."""
    fv = k1["fields"].get(key)
    return isinstance(fv, dict) and not value_of(k1, key) and fv["confidence"] == "low" and not fv["corrected"]


def _amounts(k1: dict, *keys) -> list | None:
    """The boxes' amounts, a blank one as None. None when one of them can't be relied on."""
    amounts = []
    for key in keys:
        text = value_of(k1, key)
        number = _amount_number(text) if text else None
        if _unclear(k1, key) or text and number is None:
            return None
        amounts.append(number)
    return amounts


def own_checks(k1: dict) -> list:
    """Checks that need only this K-1."""
    found = []
    guaranteed = _amounts(k1, "box_4a", "box_4b", "box_4c")
    if guaranteed and any(a is not None for a in guaranteed):
        a, b, total = guaranteed
        parts = (a or Decimal(0)) + (b or Decimal(0))
        if total is None and parts:
            found.append(f"box_4c: this is empty, but Boxes 4a and 4b come to {parts:,}. {_CHECK}")
        elif total is not None and parts != total:
            found.append(f"box_4c: Boxes 4a and 4b come to {parts:,}, but Box 4c says {total:,}. {_CHECK}")
    dividends = _amounts(k1, "box_6a", "box_6b")
    if dividends and dividends[1] is not None and dividends[1] > (dividends[0] or 0):
        found.append("box_6b: qualified dividends are part of ordinary dividends, but Box 6b is more than "
                     f"Box 6a. {_CHECK}")
    ending = _amounts(k1, "capital_ending")
    if value_of(k1, "final_k1") == "Yes" and ending and ending[0]:
        found.append(f"capital_ending: this is marked as the final K-1, but the ending capital account is "
                     f"{ending[0]:,}, not zero. {_CHECK}")
    return found


def full_id(text: str) -> str:
    """The nine digits of an SSN or EIN, or "" when it is masked or incomplete."""
    digits = re.sub(r"[\s-]", "", text)
    return digits if re.fullmatch(r"\d{9}", digits) else ""


def plain_name(text: str) -> str:
    """A name without capitals, punctuation and spacing, to compare it by."""
    return " ".join(re.sub(r"[^\w\s]", "", text.casefold()).split())


def _year(k1: dict) -> str:
    return "" if k1["tax_year"] == "unknown" else k1["tax_year"]


def _same_k1_key(k1: dict):
    """What makes two K-1s the same one, or None when that can't be told."""
    partner = full_id(k1["partner_ein"]) or (k1["partner_ein"], plain_name(k1["partner_name"]))
    partnership = full_id(k1["partnership_ein"]) or plain_name(k1["partnership_name"])
    if not partnership or not full_id(k1["partner_ein"]) and not partner[1]:
        return None
    return k1.get("form", "1065"), partner, partnership, _year(k1)


def _others(names: list) -> str:
    names = list(dict.fromkeys(f"\"{n}\"" for n in names))
    return ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")


def batch_checks(k1s: dict) -> dict:
    """{id: warnings} from comparing the K-1s with each other."""
    found = defaultdict(list)
    readable = {fid: k for fid, k in k1s.items() if not k["errors"]}

    same = defaultdict(list)
    for fid, k in readable.items():
        if key := _same_k1_key(k):
            same[key].append(fid)
    for fids in same.values():
        for fid in fids if len(fids) > 1 else []:
            amended = any(value_of(k1s[f], "amended_k1") == "Yes" for f in fids)
            found[fid].append(f"duplicate: This K-1 is here {len(fids)} times: same partner, partnership and year. "
                              + ("One of them is marked as amended. Keep only the right one."
                                 if amended else "Check that it isn't counted twice."))

    for id_key, name_key, text in (
            ("partnership_ein", "partnership_name", "the same partnership EIN also comes with the name"),
            ("partner_ein", "partner_name", "the same partner SSN or TIN also comes with the name")):
        by_id = defaultdict(list)
        for fid, k in readable.items():
            if full_id(k[id_key]) and plain_name(k[name_key]):
                by_id[full_id(k[id_key])].append(fid)
        for fids in by_id.values():
            for fid in fids:
                own = plain_name(k1s[fid][name_key])
                others = [k1s[f][name_key] for f in fids if plain_name(k1s[f][name_key]) != own]
                if others:
                    found[fid].append(f"{name_key}: {text} {_others(others)}. {_CHECK}")

    years = Counter(_year(k) for k in readable.values() if _year(k))
    if len(years) > 1:
        most = max(years.values())
        usual = [y for y, n in years.items() if n == most]
        for fid, k in readable.items():
            if _year(k) and (len(usual) > 1 or _year(k) != usual[0]):
                found[fid].append(f"tax_year: this K-1 is for {_year(k)}, but others here are for "
                                  f"{' and '.join(sorted(y for y in years if y != _year(k)))}. Check the year.")
    return found


def _without_ids(warning: str, known: set) -> str:
    """The warning with ID numbers replaced. Nine digits in a row can be an amount, so
    they only count when they are one of this K-1's own ID numbers."""
    def hide(match):
        digits, gaps = re.sub(r"\D", "", match[0]), re.sub(r"[\dXx*#]", "", match[0])
        is_amount = gaps in ("", ".") and len(digits) == 9 and digits not in known
        return match[0] if is_amount else "[ID number]"
    if warning.startswith(("partner_ein:", "partnership_ein:")):      # also one with too few digits
        warning = re.sub(r"\d(?:[\s-]*\d){3,}", "[ID number]", warning)
    return ID_RE.sub(hide, warning)


def all_warnings(k1s: dict) -> dict:
    """{id: every warning}: what the extractor said, then these checks. Without ID numbers."""
    between, found = batch_checks(k1s), {}
    for fid, k in k1s.items():
        known = {full_id(k["partner_ein"]), full_id(k["partnership_ein"])}
        found[fid] = [_without_ids(w, known) for w in
                      k["warnings"] + (own_checks(k) if not k["errors"] else []) + between.get(fid, [])]
    return found
