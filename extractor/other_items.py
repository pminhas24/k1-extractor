"""Items that the box-by-box rules can't read: the tax year, the Final and Amended
K-1 checkboxes, and Items J, M and N.

Like everything in the extractor these never guess. What isn't clear comes back
blank ("low") with a warning in the same "field_key: text" form.
"""
import re

from extractor.field_extractor import (
    MARK_TEXTS, _center_x, _doctop, _inside, _mid, _option_state, _vcenter, find_all_label_positions,
    find_label_position, option_mark, without_unclear,
)
from extractor.models import FieldValue

_ROW = 4.0               # words whose tops differ less are on one printed line
_BY_HAND = "Check the PDF and enter it by hand."


# ------------------------------------------------------------------- tax year

_YEAR_RE = re.compile(r"^20\d\d$")
# What the form prints right before its own year: its title (at the top and in the
# footer) and "For calendar year 2025". A date printed by software has none of these.
_BEFORE_THE_YEAR = (["schedule", "k-1"], ["schedule", "k-1", "form", "1065"], ["calendar", "year"])


def _plain(word: dict) -> str:
    return re.sub(r"[\u2010-\u2015\u2212]", "-", word["text"]).lower().strip("().,:;")


def _lines(words: list) -> list:
    rows = []
    for w in sorted(words, key=_doctop):
        if rows and _doctop(w) - _doctop(rows[-1][0]) < _ROW:
            rows[-1].append(w)
        else:
            rows.append([w])
    return [sorted(row, key=lambda w: w["x0"]) for row in rows]


def find_tax_year(printed_words: list) -> tuple:
    """(year or "", its words, problem or ""). Only a year printed where the form prints
    its own counts. Two different ones, or a year anywhere else, is a problem."""
    found, others = [], []
    for line in _lines(printed_words):
        texts = [_plain(w) for w in line]
        for i, w in enumerate(line):
            if not _YEAR_RE.match(texts[i]):
                continue
            own = any(texts[max(0, i - len(before)):i] == before for before in _BEFORE_THE_YEAR)
            (found if own else others).append((texts[i], w))
    years = list(dict.fromkeys(year for year, _ in found))
    if len(years) == 1:
        return years[0], [found[0][1]], ""
    if years:
        return "", [w for _, w in found], f"found {' and '.join(years)} as the form's year. {_BY_HAND}"
    if others:
        return "", [], (f"found {others[0][0]} on the page, but not where the form prints its year, so it may be "
                        f"another date. {_BY_HAND}")
    return "", [], f"not found on the PDF. {_BY_HAND}"


# ------------------------------------------------------------------ checkboxes

_NEAR_A_BOX = 9.0        # a mark this close to a box, but not in it, may belong to it


def _checkbox(words: list, x0: float, row: float, checkboxes: dict) -> tuple:
    """("yes", "no", "unclear" or "no box", the box it says so or None) for the box left of
    the text that starts at x0 on the line with its middle at row."""
    boxes = checkboxes.get("boxes", [])
    marks, unclear_boxes = without_unclear(
        boxes, [*checkboxes.get("marks", []), *(w for w in words if w["text"].strip() in MARK_TEXTS)])
    if option_mark(x0, row, unclear_boxes, []):
        return "unclear", None
    has_box, checked = _option_state(x0, row, boxes, marks)
    if checked:
        ticked = [b for b in boxes if b.get("checked") or any(_inside(m, b) for m in marks)]
        return "yes", option_mark(x0, row, ticked, marks)
    own = option_mark(x0, row, boxes, [])
    loose = [m for m in marks if m.get("source") != "glyph" or m.get("standalone")]
    if own and any(abs(_center_x(m) - _center_x(own)) <= _NEAR_A_BOX
                   and abs(_vcenter(m) - _vcenter(own)) <= _NEAR_A_BOX
                   and not any(_inside(m, b) for b in boxes) for m in loose):
        return "unclear", None
    return ("no" if has_box else "no box"), own


def read_ticked(words: list, label: str, checkboxes: dict | None) -> tuple:
    """(value, mark, problem) for a single checkbox such as "Final K-1": "Yes", "No", or
    "" when there is no box to be seen."""
    plain = [w for w in words if w["text"].strip() not in MARK_TEXTS]
    states = [_checkbox(words, bb["x0"], _vcenter(bb["words"][0]), checkboxes or {})
              for bb in find_all_label_positions(plain, label)]
    for wanted, value in (("unclear", ""), ("yes", "Yes"), ("no", "No")):
        for state, mark in states:
            if state == wanted:
                return value, mark, "there is a mark near this checkbox, but not clearly in it. " \
                                    "Check the PDF and enter Yes or No by hand." if wanted == "unclear" else ""
    return "", None, ""


ITEM_M_QUESTION = "Did the partner contribute property with a built-in gain (loss)"


def read_item_m(words: list, checkboxes: dict | None) -> tuple:
    """(value, mark, problem) for Item M, answered with a Yes and a No box."""
    plain = [w for w in words if w["text"].strip() not in MARK_TEXTS]
    question = find_label_position(plain, ITEM_M_QUESTION)
    if question is None:
        return "", None, ""
    by_hand = "Check the PDF and enter Yes or No by hand."
    answers = {}
    for w in plain:
        text = w["text"].lower()
        if text in ("yes", "no") and -2 <= _mid(w) - _mid(question) <= 25 and w["x0"] < question["x1"]:
            answers.setdefault(text, _checkbox(words, w["x0"], _vcenter(w), checkboxes or {}))
    states = [state for state, _ in answers.values()]
    if len(answers) < 2 or "unclear" in states or states == ["no box"] * 2:
        return "", None, f"the Yes and No checkboxes could not be read reliably. {by_hand}"
    ticked = [(text, mark) for text, (state, mark) in answers.items() if state == "yes"]
    if len(ticked) == 2:
        return "", None, f"both Yes and No appear marked. {by_hand}"
    return (ticked[0][0].capitalize(), ticked[0][1], "") if ticked else ("", None, "")


# ---------------------------------------------------------------------- Item J

_PERCENT_RE = re.compile(r"^(?:\d{1,3}(?:\.\d*)?|\.\d+)%?$")
_ITEM_J_HEIGHT = 75.0    # the last row of Item J is at most this far below its heading
_ITEM_J_NEAR = 12.0      # a number this close above or below the table is named, not dropped
_ITEM_J_ROW = 4.0        # a percentage is at most this far above or below its row's label


def read_item_j(words: list, label_bboxes: dict) -> tuple:
    """({field_key: FieldValue without its place}, {field_key: words}, warnings, claimed ids).

    Item J is a small table: rows Profit, Loss and Capital, columns Beginning and Ending."""
    printed = [w for w in words if "form_field" not in w]
    fields, places, warnings, claimed = {}, {}, [], set()
    heading = find_label_position(printed, "share of profit, loss, and capital")
    if heading is None:
        return fields, places, warnings, claimed
    column_end = min((bb["x0"] - 30 for k, bb in label_bboxes.items()
                      if bb is not None and k.startswith("box_") and bb["x0"] > heading["x1"]), default=float("inf"))
    area = [w for w in words if 3 < _doctop(w) - _doctop(heading) <= _ITEM_J_HEIGHT and w["x0"] < column_end]
    rows = {}
    for w in area:
        name = w["text"].lower()
        if name in ("profit", "loss", "capital") and "form_field" not in w and w["x0"] <= heading["x0"]:
            rows.setdefault(name, w)
    heads = {w["text"].lower(): w for w in area if w["text"].lower() in ("beginning", "ending")
             and "form_field" not in w and (not rows or _doctop(w) < min(map(_doctop, rows.values())))}
    if len(rows) < 3:
        return fields, places, warnings, claimed
    structure = {id(w) for w in [*rows.values(), *heads.values()]}
    top = min(_doctop(w) for w in rows.values()) - 3
    bottom = max(_doctop(w) + w["bottom"] - w["top"] for w in rows.values()) + 3
    cells = {}
    for w in area:
        text = w["text"].strip()
        if id(w) in structure or text in ("%", ".") or w["x0"] < heading["x0"] - 30:
            continue
        in_table = top <= _mid(w) <= bottom
        if not in_table and not (top - _ITEM_J_NEAR <= _mid(w) <= bottom + _ITEM_J_NEAR
                                 and any(c.isdigit() for c in text)):
            continue
        distance, name = min((abs(_mid(w) - _mid(label)), n) for n, label in rows.items())
        columns = ["beginning", "ending"]
        if len(heads) == 2:
            split = (heads["beginning"]["x1"] + heads["ending"]["x0"]) / 2
            on_the_line = "form_rect" not in w and w["x0"] < split < w["x1"]
            columns = columns if on_the_line else [columns[_center_x(w) >= split]]
        clear = in_table and len(columns) == 1 and distance <= _ITEM_J_ROW
        for column in columns:
            cells.setdefault(f"item_j_{name}_{column}", []).append((w, clear))
        claimed.add(id(w))
    # A number just outside the table means the whole item may be printed a row off.
    outside = any(not top <= _mid(w) <= bottom for found in cells.values() for w, _ in found)
    for key, found in cells.items():
        found.sort(key=lambda c: c[0]["x0"])
        places[key] = [w for w, _ in found]
        text = "".join(w["text"] for w in places[key])
        if outside or not all(clear for _, clear in found) or not _PERCENT_RE.match(text) or len(
                [w for w in places[key] if any(c.isdigit() for c in w["text"])]) != 1:
            shown = " ".join(w["text"] for w in places[key])
            fields[key] = FieldValue("", "low")
            warnings.append(f"{key}: found \"{shown}\", which is not one clear percentage in this place. {_BY_HAND}")
            continue
        value = text.rstrip("%").rstrip(".")
        fields[key] = FieldValue(value, "high")
        if float(value) > 100:
            fields[key].confidence = "low"
            warnings.append(f"{key}: {value}% is more than 100%. Check it against the PDF.")
    return fields, places, warnings, claimed


# ---------------------------------------------------------------------- Item N

def item_n_labels(printed_words: list) -> dict:
    """The labels of Item N's two rows. "Beginning" and "Ending" alone also occur
    elsewhere, so they only count right below Item N's own heading."""
    heading = find_label_position(printed_words, "Net Unrecognized Section 704(c)")
    found = {"item_n_beginning": None, "item_n_ending": None}
    for w in printed_words if heading else []:
        key = f"item_n_{w['text'].lower()}"
        if key in found and found[key] is None and 3 < _doctop(w) - _doctop(heading) <= 35 and w["x0"] < heading["x1"]:
            found[key] = {"x0": w["x0"], "x1": w["x1"], "top": w["top"], "bottom": w["bottom"],
                          "doctop": _doctop(w), "words": [w]}
    return found
