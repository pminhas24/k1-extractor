"""This year's K-1s beside last year's, from a saved-work file.

Two K-1s belong together only when the partnership's EIN and the partner's SSN or
TIN are the same. A masked number (XXX-XX-1234) counts only together with the same
name. A name alone never does. Whatever can't be matched is listed with the reason.
"""
from collections import defaultdict
from decimal import Decimal

from checks import full_id, plain_name, value_of
from extractor.orchestrator import _amount_number
from form_labels import GROUPS, TEXT_FIELDS, field_name, form_item, problem_text

EMPTIED, NEW, UNCLEAR, CHANGED = "Filled last year, empty now", "New this year", "Unclear, check the PDF", "Changed"

# What the match itself is made of, and the year, which is in the heading.
_NOT_COMPARED = frozenset({"partnership_ein", "partner_ein", "tax_year"})
_TICKS = frozenset({"final_k1", "amended_k1"})      # "No" is an empty box


def _match_key(k1: dict):
    """(key, None), or (None, why this K-1 can't be matched)."""
    if k1["errors"]:
        return None, problem_text(k1["errors"][0])
    partnership = full_id(k1["partnership_ein"])
    if not partnership:
        return None, "The partnership's EIN is missing or incomplete."
    partner = full_id(k1["partner_ein"])
    if not partner:
        name, number = plain_name(k1["partner_name"]), "".join(c for c in k1["partner_ein"] if c.isdigit())
        if len(number) < 4 or not name:
            return None, "The partner's SSN or TIN is missing or incomplete."
        partner = (number, name)
    return (k1.get("form", "1065"), partnership, partner), None


def _cells(k1: dict, key: str) -> dict:
    """{(code, occurrence): (text, unclear)}; code "" for a plain box."""
    fv, found = k1["fields"].get(key), {}
    for v in fv if isinstance(fv, list) else [fv] if fv else []:
        code, n = v.get("code", ""), 0
        while (code, n) in found:
            n += 1
        text = v["value"].strip()
        if key in _TICKS and text == "No":
            text = ""
        found[(code, n)] = (text, v["confidence"] == "low" and not v["corrected"])
    return found


def _money(number: Decimal) -> str:
    return f"{number:,}"


def _row(key: str, code: str, last: tuple, now: tuple):
    (before, before_unclear), (after, after_unclear) = last, now
    if not (before or after or before_unclear or after_unclear):
        return None
    numbers = [None if key in TEXT_FIELDS else _amount_number(t) if t else None for t in (before, after)]
    if key == "capital_withdrawals":      # money out, whichever way the PDF prints it, as in the Excel file
        numbers = [n if n is None else -abs(n) for n in numbers]
        before, after = (f"({-n:,})" if n else t for n, t in zip(numbers, (before, after)))
    change = note = ""
    if before_unclear or after_unclear:
        note = UNCLEAR
    elif before and not after:
        note = EMPTIED
    elif after and not before:
        note = NEW
    elif None not in numbers:
        change = _money(numbers[1] - numbers[0]) if numbers[0] != numbers[1] else "0"
    elif plain_name(before) != plain_name(after):
        note = CHANGED
    return {"key": key, "item": f"{form_item(key)} {code}".strip(), "name": field_name(key),
            "last": before, "now": after, "change": change, "note": note,
            "same": not note and change in ("", "0")}


def _year(k1: dict) -> str:
    return "" if k1["tax_year"] == "unknown" else k1["tax_year"]


def _year_note(now: str, last: str) -> str:
    if not now or not last:
        return "The tax year is missing on one of the two K-1s, so check that they really are a year apart."
    if now == last:
        return f"Both are for {now}, so one of them is not last year's K-1."
    if int(now) - int(last) != 1:
        return f"These are for {last} and {now}, not for one year and the next."
    return ""


def _capital_note(now: dict, last: dict) -> str:
    before, after = value_of(last, "capital_ending"), value_of(now, "capital_beginning")
    numbers = [_amount_number(t) if t else None for t in (before, after)]
    unclear = [fv["confidence"] == "low" and not fv["corrected"] for fv in (
        last["fields"]["capital_ending"], now["fields"]["capital_beginning"])]
    if not before and not after and not any(unclear):
        return ""
    if None in numbers or any(unclear):
        return ("Last year's ending capital account could not be compared with this year's beginning one, "
                "because one of them is empty or unclear.")
    if numbers[0] != numbers[1]:
        return (f"Last year's ending capital account is {_money(numbers[0])}, but this year's beginning one is "
                f"{_money(numbers[1])}.")
    return ""


def _pair(now_id: str, now: dict, last: dict) -> dict:
    years = _year(now), _year(last)
    notes = [_year_note(*years)]
    if not all(years) or int(years[0]) - int(years[1]) == 1:
        notes.append(_capital_note(now, last))
    rows = []
    for _, _, keys in GROUPS:
        for key in keys:
            if key in _NOT_COMPARED:
                continue
            before, after = _cells(last, key), _cells(now, key)
            for code in sorted({*before, *after}):
                rows.append(_row(key, code[0], before.get(code, ("", False)), after.get(code, ("", False))))
    return {"id": now_id, "partner": now["partner_name"], "partnership": now["partnership_name"],
            "year": years[0], "last_year": years[1], "notes": [n for n in notes if n],
            "rows": [r for r in rows if r]}


def compare(now: dict, last: dict) -> dict:
    """now and last: {id: K-1} as in the session.
    {"pairs", "only_now", "only_last"}, the last two with a reason each."""
    found, why = {}, {}
    for side, k1s in (("now", now), ("last", last)):
        found[side] = defaultdict(list)
        for fid, k in k1s.items():
            key, why[side, fid] = _match_key(k)
            if key:
                found[side][key].append(fid)
    pairs, matched = {}, set()
    for key, fids in found["now"].items():
        others = found["last"].get(key, [])
        if len(fids) == len(others) == 1:
            pairs[fids[0]] = _pair(fids[0], now[fids[0]], last[others[0]])
            matched.add(others[0])
        elif others:
            for side, ids in (("now", fids), ("last", others)):
                for fid in ids:
                    why[side, fid] = ("More than one K-1 has this partnership and partner, so it is not clear which "
                                      "ones belong together.")

    def rest(side, k1s, done, other):
        return [{"id": fid, "partner": k["partner_name"], "partnership": k["partnership_name"], "year": _year(k),
                 "reason": why[side, fid] or f"No K-1 from {other} has the same partnership EIN and partner number."}
                for fid, k in k1s.items() if fid not in done]

    return {"pairs": [pairs[fid] for fid in now if fid in pairs],
            "only_now": rest("now", now, pairs, "last year"), "only_last": rest("last", last, matched, "this year")}
