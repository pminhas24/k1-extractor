import re
from dataclasses import replace
from decimal import Decimal, InvalidOperation

import pdfplumber

from extractor.models import ExtractionResult, FieldValue, MultiCodeField
from extractor.field_map import FIELD_MAP
from extractor.fingerprint import detect_vendor
from extractor.page_grouper import FORM, OTHER, group_pages, other_form
from extractor.checkboxes import collect_checkboxes
from extractor.form_fields import collect_form_words, has_form
from extractor.scans import BLANK, PICTURE, RECOGNISED, SCAN, page_look
from extractor.other_items import find_tax_year, item_n_labels, read_item_j, read_item_m, read_ticked
from extractor.identity import find_tin, item_area_bottom, looks_like_address, tin_words
from extractor.field_extractor import (
    find_field_label,
    find_label_position,
    is_same_spot,
    read_item_g,
    find_value_right,
    text_lines_below,
    find_form_value_under,
    form_line_amount,
    in_column,
    unread_form_lines,
    extract_multi_code_section,
    column_right_limits,
    place_amounts,
    box_number_tokens,
    beginning_ending_split,
    split_columns,
    doubtful_small_numbers,
    form_text_ids,
    is_amount_word,
    is_reference_word,
    join_split_parentheses,
    reference_number_ids,
    reference_text,
    stray_numbers,
    drop_page_numbers,
    not_amount_numbers,
    unclaimed_form_amounts,
    MARK_TEXTS,
)
from extractor.coordinate_validator import load_bounds, validate_coordinate

# Multi-code columns: codes are printed in a narrow box just LEFT of the box's
# label text on the 2025 form (e.g. code "Z" at x~454, "Other information" at 471).
_CODE_COLUMN_LEFT = 30.0

# Fields whose values are identifiers or free text — dollar validation is skipped for these.
_ITEM_N = ("item_n_beginning", "item_n_ending")
# The numbers in the form's own last line: its name, web address, catalog number and year.
_LAST_LINE_RE = re.compile(r"^\(?1065[).,]*$|^(?:www\.)?irs\.gov/\w+\.?$|^\d{5}[A-Z]$|^20\d\d$", re.I)

_NON_AMOUNT_FIELDS = frozenset({
    "partnership_name", "partnership_ein",
    "partner_name", "partner_ein", "partner_type", "entity_type",
})

# Identity fields present on every valid K-1 (unlike box amounts, which are
# legitimately blank on most returns). A "not_found" result here means the
# extractor failed to read something that should be on the page, not that the
# taxpayer left it blank — surfaced as a warning so it doesn't look identical
# to a correctly-extracted value in the UI.
_REQUIRED_FIELDS = _NON_AMOUNT_FIELDS

# Item G (2025 form) outcomes that need a person to look at the PDF. The field
# is flagged "low" (amber in the UI) with an empty value, never guessed.
_ITEM_G_WARNINGS = {
    "none": ("partner_type: Item G (general or limited partner): neither checkbox "
             "is marked on the PDF. Check the PDF and enter the partner type by hand."),
    "both": ("partner_type: Item G (general or limited partner): both checkboxes "
             "appear marked. Check the PDF and enter the partner type by hand."),
    "unreadable": ("partner_type: Item G (general or limited partner): the checkboxes "
                   "could not be read reliably. Check the PDF and enter the partner "
                   "type by hand."),
}


def _form_warning(problem: str) -> str:
    return (f"form_fields: {problem}, so typed values may be missing. Print the PDF to a "
            f"new PDF (this flattens the form) and upload that, or check every value by hand.")


def _place(words: list) -> tuple | None:
    """The box around some words on their page, or None. A typed value has the place
    of its form field: where its letters are drawn inside the field isn't known."""
    spots = []
    for w in filter(None, words):
        if "form_rect" in w:
            offset = w["doctop"] - w["top"]
            x0, top, x1, bottom = w["form_rect"]
            spots.append((x0, top - offset, x1, bottom - offset))
        else:
            spots.append((w["x0"], w["top"], w["x1"], w["bottom"]))
    if not spots:
        return None
    return (*(round(float(min(s[i] for s in spots)), 1) for i in (0, 1)),
            *(round(float(max(s[i] for s in spots)), 1) for i in (2, 3)))


def _placed_amounts(words: list) -> tuple:
    """(distinct amounts, typed texts that aren't an amount) for one box's words."""
    lines = {}
    for w in words:
        lines.setdefault(w.get("form_line", id(w)), []).append(w)
    amounts, unread = [], []
    for line in lines.values():
        texts = [w["text"] for w in line]
        if "form_field" in line[0]:
            amount = form_line_amount(texts)
        else:
            amount = texts[0] if is_amount_word(texts[0]) else ""
        if amount:
            amounts.append(amount)
        else:
            unread.append(" ".join(texts))
    return list(dict.fromkeys(amounts)), unread


_CAPITAL_KEYS = ("capital_beginning", "capital_contributions", "capital_net_income",
                 "capital_other", "capital_withdrawals", "capital_ending")


def _amount_number(text: str):
    """A printed amount as a Decimal: (1,234) and -1,234 are negative. None if unreadable."""
    text = text.strip().replace("$", "").replace(",", "")
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()")
    if text.startswith("-"):
        negative, text = True, text[1:]
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    if not number.is_finite():
        return None
    return -number if negative else number


def _capital_total_warning(fields: dict) -> str:
    """A warning when all six capital amounts were read and don't add up.

    beginning + contributions + net income + other - withdrawals should equal
    ending. Withdrawals are subtracted whether printed as 7,500 or (7,500). The
    values themselves are never changed."""
    numbers = []
    for key in _CAPITAL_KEYS:
        fv = fields.get(key)
        if not isinstance(fv, FieldValue) or not fv.value:
            return ""
        number = _amount_number(fv.value)
        if number is None:
            return ""
        numbers.append(number)
    beginning, contributions, net_income, other, withdrawals, ending = numbers
    total = beginning + contributions + net_income + other - abs(withdrawals)
    if total == ending:
        return ""
    return (f"capital_account: beginning + contributions + net income + other - withdrawals "
            f"comes to {total:,}, but the ending capital account is {ending:,}. The amounts "
            f"are shown as printed. Check the PDF.")


def _confidence(field_key: str, label_bbox: dict, bounds: dict | None, warnings: list) -> str:
    # Coordinate validation: only when a calibration file exists.
    # Without calibration, skip validation and treat all values as high confidence.
    if bounds is None:
        return "high"
    confidence = validate_coordinate(
        field_key, x=label_bbox["x0"], y=label_bbox["top"], page=1, bounds=bounds,
    )
    if confidence == "low":
        warnings.append(f"low_confidence: {field_key}")
    return confidence


def _extract_fields(all_words: list, bounds: dict | None, checkboxes: dict | None = None,
                    page_number: int = 1) -> tuple:
    """Run Pass 3 + Pass 4 over all words. Returns (fields_dict, warnings_list).

    checkboxes: optional checkbox evidence (extractor.checkboxes) for the same
    page group, used for checkbox-answered items such as 2025 Item G.
    """
    fields = {}
    warnings = []

    def read(value, confidence, words):
        """A value with the place it was read from. For a box left blank, the place
        of what was found there."""
        box = _place(words)
        return FieldValue(value=value, confidence=confidence, page=page_number if box else 0, box=box)

    all_words = join_split_parentheses(all_words)
    # Labels and box numbers are printed on the page, never typed into a field.
    printed_words = [w for w in all_words if "form_field" not in w]

    # Locate every field's label position first. Multi-code sections need to know
    # where the NEXT field's label sits (in any order) so codes never bleed past it.
    label_bboxes = {
        field_key: find_field_label(printed_words, field_def)
        for field_key, field_def in FIELD_MAP.items() if "reader" not in field_def
    }
    label_bboxes.update(item_n_labels(printed_words))
    # 2025 Item G: checkboxes instead of text. None means no Item G row on this
    # page group, so partner_type falls back to the legacy Item H text label.
    item_g = read_item_g(printed_words, checkboxes)
    if item_g is not None:
        label_bboxes["partner_type"] = item_g["label_bbox"]
    # All words that make up ANY field's label, keyed by owning field, so a
    # text-value search for one field can exclude every OTHER field's label
    # words -- stops a neighbouring box's label bleeding into a free-text
    # answer on the same row in two-column layouts.
    label_word_ids_by_field = {
        field_key: {id(w) for w in bbox["words"]}
        for field_key, bbox in label_bboxes.items() if bbox is not None
    }
    all_label_word_ids = {wid for ids in label_word_ids_by_field.values() for wid in ids}
    found_labels = {k: bb for k, bb in label_bboxes.items() if bb is not None}
    # Where the next column starts to the right of each label (Part III has two).
    right_limits = column_right_limits(printed_words, found_labels)
    box_numbers = box_number_tokens(printed_words, found_labels)
    structural_ids = all_label_word_ids | {
        id(w) for w in not_amount_numbers(printed_words, box_numbers)}
    # Every amount word goes to exactly one label: same line to its left, else the
    # nearest label just above it, within its own column. Labels' own words
    # ("179", "1250") and check marks are never amounts.
    # In a check-mark font the letter behind a tick is often "4": not a number.
    ticks = [m for m in (checkboxes or {}).get("marks", []) if m.get("standalone")]
    mark_ids = {id(w) for w in printed_words if w.get("text", "").strip() in MARK_TEXTS
                or len(w["text"]) == 1 and any(is_same_spot(w, m) for m in ticks)}
    # The form's last line ("... Instructions for Form 1065.") is right below Item N.
    last_line = find_label_position(printed_words, "For Paperwork Reduction Act Notice")
    below_ids, over_it = set(), []
    if last_line and all(bb["doctop"] < last_line["doctop"] for bb in found_labels.values()):
        below_ids = {id(w) for w in printed_words if w["doctop"] >= last_line["doctop"] - 3}
        # An amount printed over that line: Item N is a row too low, so neither row can be trusted.
        ending = found_labels.get("item_n_ending")
        limit = right_limits.get("item_n_ending", float("inf"))
        # Its amounts are in the right half of the column; a software's page number is at the left.
        over_it = [w for w in printed_words if ending and abs(w["doctop"] - last_line["doctop"]) < 8
                   and w["x0"] < limit < float("inf") and (w["x0"] + w["x1"]) / 2 > (ending["x1"] + limit) / 2
                   and any(c.isdigit() for c in w["text"]) and not _LAST_LINE_RE.search(w["text"])]
    placed, unclear = place_amounts(all_words, found_labels,
                           exclude_word_ids=structural_ids | mark_ids | below_ids,
                           limits=right_limits)

    # "See Stmt 24" names a page, not an amount.
    form_sentences = form_text_ids(printed_words)
    reference_ids = reference_number_ids(printed_words, structural_ids | form_sentences)
    # "STMT" where an amount belongs: the box isn't empty, its amount is elsewhere.
    references, _ = place_amounts(printed_words, found_labels, limits=right_limits,
                                  exclude_word_ids=structural_ids | form_sentences,
                                  accepts=is_reference_word)

    claimed_ids = set()     # words some box has read or flagged

    def read_amount(field_key, label_bbox, box_words, near, referring):
        """One amount box: its value, or blank with a warning that says what was found.
        near: words close to this row but not clearly on its line. referring: words
        such as "STMT" where the amount belongs."""
        right_limit = right_limits.get(field_key, right_limits.get(field_key.removesuffix("_beginning")))
        doubtful = doubtful_small_numbers(
            box_words, printed_words, label_bbox, right_limit,
            own_number=field_key.removeprefix("box_"), label_ids=structural_ids,
            reference_ids=reference_ids)
        # An amount near a capital or liability row but not on its line
        # (or on two rows' lines at once) could be this row's or the next
        # one's: never guessed. Beside a clear amount of this row, a
        # doubtful small number there (a page number, a check mark) is not
        # an amount.
        if near and any(w not in doubtful for w in box_words):
            not_amounts = doubtful_small_numbers(
                near, printed_words, label_bbox, right_limit,
                own_number="", label_ids=structural_ids)
            near = [w for w in near if w not in not_amounts]
        if near:
            fields[field_key] = read("", "low", box_words + near)
            found = [w["text"] for w in box_words + near]
            warnings.append(
                f"{field_key}: found {', '.join(found)} close to this row but not clearly "
                f"on its line, so it may belong to the row next to it. Check the PDF "
                f"and enter it by hand."
            )
            return
        if doubtful and len(doubtful) == len(box_words):
            fields[field_key] = read("", "low", box_words)
            refers = [reference_text(printed_words, referring[0], structural_ids)] \
                if referring else []
            numbers = [w["text"] for w in doubtful if not any(w["text"] in r.split() for r in refers)]
            warnings.append(
                f"{field_key}: found {', '.join(refers + numbers)}, which could "
                f"be an amount, a box number or a statement number. Check the PDF "
                f"and enter it by hand."
            )
            return
        # Next to a clear amount, a doubtful number is the box number.
        box_words = [w for w in box_words if w not in doubtful]
        values, unread = _placed_amounts(box_words)
        if unread:
            fields[field_key] = read("", "low", box_words)
            warnings.append(
                f"{field_key}: found \"{'; '.join(unread + values)}\", which is not one "
                f"clear amount. Check the PDF and enter it by hand."
            )
        elif not values and referring:
            fields[field_key] = read("", "low", referring)
            warnings.append(
                f"{field_key}: found "
                f"\"{reference_text(printed_words, referring[0], structural_ids)}\" instead "
                f"of an amount. Look up the amount on that page and enter it by hand."
            )
        elif not values:
            fields[field_key] = FieldValue(value="", confidence="not_found")
        elif len(values) == 1:
            fields[field_key] = read(
                values[0], _confidence(field_key, label_bbox, bounds, warnings), box_words)
        else:
            fields[field_key] = read("", "low", box_words)
            warnings.append(
                f"{field_key}: found more than one amount for this box "
                f"({', '.join(values)}). Check the PDF and enter the right one by hand."
            )

    for field_key, field_def in FIELD_MAP.items():
        if "reader" in field_def and field_def["reader"] != "item_n":
            fields.setdefault(field_key, FieldValue(value="", confidence="not_found"))
            continue
        direction = field_def["search_direction"]
        is_multi = field_def.get("multi_code", False)

        label_bbox = label_bboxes[field_key]
        if label_bbox is None:
            fields[field_key] = FieldValue(value="", confidence="not_found")
            continue


        if field_key == "partner_type" and item_g is not None:
            if item_g["status"] == "checked":
                fields[field_key] = read(
                    item_g["value"], _confidence(field_key, label_bbox, bounds, warnings), [item_g["mark"]])
            else:
                fields[field_key] = FieldValue(value="", confidence="low")
                warnings.append(_ITEM_G_WARNINGS[item_g["status"]])
            continue

        if is_multi:
            # Bound the section to this box's own column, from its label down to
            # the next label in the same column, so codes never leak into the
            # next box or across into the other Part III column. doctop (document
            # y) is used so multi-page groups work.
            label_doctop = label_bbox.get("doctop", label_bbox["top"])
            col_left = label_bbox["x0"] - _CODE_COLUMN_LEFT
            col_right = right_limits.get(field_key, float("inf"))
            # The next box below in this column starts at its label, or at its
            # printed box number (boxes such as 21 have no field of their own).
            later = [
                bb.get("doctop", bb["top"]) for k, bb in found_labels.items()
                if k != field_key and col_left <= bb["x0"] < col_right
                and bb.get("doctop", bb["top"]) > label_doctop
            ] + [
                w.get("doctop", w["top"]) - 1 for w in box_numbers
                if col_left <= w["x0"] <= label_bbox["x0"] + 2
                and w.get("doctop", w["top"]) > label_doctop + 3
            ]
            section_end = min(later) if later else float("inf")
            section_words = [
                w for w in all_words
                if label_doctop < w.get("doctop", w["top"]) < section_end
                and in_column(w, col_left, col_right)
                and id(w) not in structural_ids
            ]
            if section_end == float("inf"):
                section_words = drop_page_numbers(section_words, label_bbox, printed_words)
            claimed_ids.update(id(w) for w in section_words)
            unread, places = [], []
            codes, orphans = extract_multi_code_section(
                [w for w in section_words if "form_field" in w or id(w) not in form_sentences], unread, places)
            fields[field_key] = [
                MultiCodeField(code=c["code"], value=c["value"],
                               confidence=_confidence(field_key, label_bbox, bounds, warnings),
                               page=page_number, box=_place(words))
                for c, words in zip(codes, places, strict=True)
            ]
            if orphans:
                warnings.append(
                    f"{field_key}: found {', '.join(orphans)} with no code letter. "
                    f"Check the PDF and add the code by hand."
                )
            unread += [line for line in unread_form_lines(section_words) if line not in unread]
            if unread:
                warnings.append(
                    f"{field_key}: found \"{'; '.join(unread)}\", which is not a code with "
                    f"an amount. Check the PDF and enter it by hand."
                )
            continue

        if field_key not in _NON_AMOUNT_FIELDS:
            # Amount field: use the amount words placed under this label.
            own = placed.get(field_key, [])
            near = unclear.get(field_key, [])
            referring = references.get(field_key, [])
            claimed_ids.update(id(w) for w in own + near)
            split = beginning_ending_split(printed_words, label_bbox) if field_key.startswith("liability_") else None
            if split is None:
                read_amount(field_key, label_bbox, own, near, referring)
                continue
            # Item K1: a Beginning and an Ending column, each read on its own.
            columns = [split_columns(words, split) for words in (own, near, referring)]
            across = columns[0][2] + columns[1][2]
            for key, side in ((f"{field_key}_beginning", 0), (field_key, 1)):
                if across:
                    fields[key] = read("", "low", across)
                    warnings.append(
                        f"{key}: found {', '.join(w['text'] for w in across)} between the Beginning and "
                        f"Ending columns. Check the PDF and enter it by hand.")
                else:
                    read_amount(key, label_bbox, *(words[side] for words in columns))
            continue

        if direction == "right":
            value_type = "text"
            other_label_word_ids = {
                wid for k, ids in label_word_ids_by_field.items() if k != field_key
                for wid in ids
            }
            value_words = []
            raw_value = find_value_right(
                all_words, label_bbox, value_type=value_type,
                exclude_word_ids=other_label_word_ids,
                right_limit=right_limits[field_key], found=value_words,
            ) or find_form_value_under(all_words, label_bbox, found=value_words)
        else:
            # Items B, E and F: only text inside the item's own area counts.
            right_limit = right_limits[field_key]
            value_labels = [bb for k, bb in found_labels.items()
                            if k.startswith(("box_", "capital_", "liability_"))]
            line_words = []
            lines = text_lines_below(
                all_words, label_bbox, right_limit,
                item_area_bottom(printed_words, label_bbox, value_labels, right_limit),
                form_ids=structural_ids, found=line_words)
            value_words = line_words[0] if lines else []
            texts = [text for text, _ in lines]
            raw_value, cut_off = lines[0] if lines else ("", False)
            problem = ""
            if field_key == "partner_ein":
                raw_value, cut_off = next(filter(None, map(find_tin, texts)), ""), False
                if raw_value:
                    value_words = next(filter(None, map(tin_words, line_words)))
                if texts and not raw_value:
                    problem = "is not an SSN or EIN"
            elif raw_value and looks_like_address(raw_value, texts[1] if texts[1:] else ""):
                problem = "looks like an address, not a name"
            if problem:
                fields[field_key] = read("", "low", line_words[0])
                warnings.append(f"{field_key}: found \"{texts[0]}\", which {problem}. "
                                f"Check the PDF and enter it by hand.")
                continue
            if cut_off:
                fields[field_key] = read(raw_value, "low", value_words)
                warnings.append(
                    f"{field_key}: the text runs into Part III and was cut off there. "
                    f"Check the PDF and complete it by hand."
                )
                continue
        if not raw_value:
            fields[field_key] = FieldValue(value="", confidence="not_found")
            continue

        confidence = _confidence(field_key, label_bbox, bounds, warnings)

        fields[field_key] = read(raw_value, confidence, value_words)

    total_warning = _capital_total_warning(fields)
    if total_warning:
        warnings.append(total_warning)

    if over_it:
        found = [*(fields[k].value for k in _ITEM_N if fields[k].value), "a number over the form's last line"]
        for field_key in _ITEM_N:
            fields[field_key] = read("", "low", [])
            warnings.append(f"{field_key}: found {' and '.join(found)}. Item N may be printed a row too "
                            f"low, so it is not clear which amount is which. Check the PDF and enter it by hand.")

    answers = {key: read_ticked(printed_words, label, checkboxes)
               for key, label in (("final_k1", "Final K-1"), ("amended_k1", "Amended K-1"))}
    answers["item_m"] = read_item_m(printed_words, checkboxes)
    for field_key, (value, mark, problem) in answers.items():
        fields[field_key] = read(value, "low" if problem else "high" if value else "not_found", [mark])
        if problem:
            warnings.append(f"{field_key}: {problem}")
    shares, share_words, share_warnings, share_ids = read_item_j(all_words, found_labels)
    for field_key, fv in shares.items():
        fields[field_key] = read(fv.value, fv.confidence, share_words[field_key])
    warnings += share_warnings
    claimed_ids |= share_ids

    # A dollar amount typed into a field that no box above claimed (a
    # layout this app doesn't know) must not vanish without a word.
    unclaimed = unclaimed_form_amounts(
        all_words, claimed_ids, found_labels,
        known_texts={fields[k].value for k in _NON_AMOUNT_FIELDS if fields[k].value})
    if unclaimed:
        warnings.append(
            f"form_fields: found {', '.join(unclaimed)} typed into the form outside the "
            f"boxes this app reads. Check the PDF; these amounts are not in the export."
        )

    # The same for every number printed in Part III and Items K to N. The box above
    # it is flagged, so the number is found from there and from its page.
    # "See Stmt 24" needs no warning out here, but "no 5000" may be an amount.
    statement_ids = {id(w) for w in printed_words if id(w) in reference_ids and any(
        is_reference_word(v) and abs(v["top"] - w["top"]) < 16 for v in printed_words)}
    for text, field_key, place in stray_numbers(
            printed_words, claimed_ids | structural_ids | statement_ids | mark_ids,
            found_labels, right_limits, box_numbers):
        if field_key is None:
            warnings.append(f"unplaced: found {text} on page {page_number}, {place}. This app doesn't read "
                            f"that place, so it is not in the export. Check the PDF.")
            continue
        fv = fields.get(field_key)
        if isinstance(fv, FieldValue) and fv.confidence == "not_found":
            fields[field_key] = FieldValue(value="", confidence="low")
        warnings.append(f"{field_key}: found {text} on page {page_number}, {place}, but not clearly in "
                        f"any box. Check the PDF and enter it by hand if it belongs here.")

    # Identity fields should never come back not_found on a real K-1; flag it
    # rather than letting it look identical to a legitimately-blank box amount.
    for field_key in _REQUIRED_FIELDS:
        fv = fields.get(field_key)
        if isinstance(fv, FieldValue) and fv.confidence == "not_found":
            warnings.append(f"not_found: {field_key} (expected on every K-1)")

    return fields, warnings


def _page_list(indices: list) -> str:
    """"Page 2", "Pages 2 and 3" or "Pages 2, 3 and 5"."""
    numbers = [str(i + 1) for i in indices]
    if len(numbers) == 1:
        return f"Page {numbers[0]}"
    return f"Pages {', '.join(numbers[:-1])} and {numbers[-1]}"


LOOKS_LIKE_A_SCAN = "This looks like a scan. Enter it by hand."


def _page_warnings(group, looks=None, others=None) -> list:
    """What the reader must know about the pages no value was read from.

    looks: what extractor.scans says about each page of the PDF.
    others: {page: form} for pages that are another form's K-1."""
    looks = looks or {}
    warnings = []
    title = "Schedule K-1 (Form 1065)"
    pages = sorted([*group.leading_page_indices, group.main_page_index, *group.continuation_page_indices])
    # No K-1 was found, but some pages are pictures: the K-1 may well be one of them.
    pictures = [i for i in pages if looks.get(i) in (SCAN, RECOGNISED, PICTURE)]
    if looks and group.kind != FORM and (pictures or all(looks[i] == BLANK for i in pages)):
        text = f"scan: {LOOKS_LIKE_A_SCAN} Nothing was read from this PDF."
        if any(looks[i] not in (SCAN, BLANK) for i in pages):
            text += f" {_page_list(pictures)} {'is a picture' if len(pictures) == 1 else 'are pictures'}."
        if len(pictures) > 1:
            text += " There may be more than one K-1."
        return [text]
    if looks.get(group.main_page_index) == RECOGNISED:
        warnings.append(f"scan: {_page_list([group.main_page_index])} looks like a scan with text recognised by "
                        f"software. Such text often has wrong digits. Check every value against the PDF.")
    for index in pages:
        if looks.get(index) == SCAN:
            warnings.append(f"scan: {_page_list([index])} looks like a scan, so nothing was read from it. "
                            f"If it is a K-1, enter it by hand.")
    unread = {i for i in pages if looks.get(i) in (SCAN, BLANK)}
    if group.kind == OTHER:
        warnings.append(f"pages: No page in this PDF looks like the first page of {title}, so nothing "
                        f"was read. If it is a K-1, enter it by hand.")
    elif group.kind != FORM:
        warnings.append(f"pages: No page in this PDF is clearly the first page of {title}. "
                        f"{_page_list([group.main_page_index])} comes closest, but nothing was read "
                        f"from it. If it is a K-1, enter it by hand.")
    others = others or {}
    for form in dict.fromkeys(others[i] for i in pages if others.get(i)):
        named = [i for i in pages if others.get(i) == form]
        one = len(named) == 1
        warnings.append(f"pages: {_page_list(named)} {'looks' if one else 'look'} like a Schedule K-1 for Form {form}. "
                        f"This app only reads Form 1065 K-1s, so nothing was read from {'it' if one else 'them'}.")
    for index in group.unclear_page_indices:
        if others.get(index):
            continue
        warnings.append(f"pages: {_page_list([index])} may be the first page of another K-1, but that "
                        f"isn't certain. Nothing was read from it. Check the PDF, and enter it by hand "
                        f"if it is one.")
    unclear = set(group.unclear_page_indices) | unread | {i for i in pages if others.get(i)}      # already named, or empty
    before = [i for i in group.leading_page_indices if i not in unclear]
    after = [i for i in group.continuation_page_indices if i not in unclear]
    if before:
        come = "comes" if len(before) == 1 else "come"
        warnings.append(f"pages: {_page_list(before)} {come} before the first K-1 in this PDF. "
                        f"Nothing on {'it' if len(before) == 1 else 'them'} is in the export.")
    if after:
        was = "was treated as an attachment" if len(after) == 1 else "were treated as attachments"
        warnings.append(f"pages: {_page_list(after)} {was} to this K-1. Amounts on "
                        f"{'it' if len(after) == 1 else 'them'} are not in the export.")
    return warnings


def _extract_group(pdf_path, raw_pages, group, vendor, tax_year, bounds,
                   page_checkboxes=None, page_forms=None, looks=None, others=None) -> ExtractionResult:
    """Run Pass 3 + 4 over one page group's form page only (no cross-partner bleed)."""
    page_indices = sorted([*group.leading_page_indices, group.main_page_index,
                           *group.continuation_page_indices])

    # The form is one page. Attachments repeat its labels with other amounts, so
    # values come from the form page only; the other pages are named in a warning.
    main = group.main_page_index
    all_w, checkboxes, form_problems = [], None, []
    if group.kind == FORM:
        all_w = list(raw_pages[main][1])
        if page_forms is not None:
            all_w += page_forms[main]["words"]
        if page_checkboxes is not None:
            checkboxes = page_checkboxes[main]
    if page_forms is not None:
        form_problems = [p for i in page_indices for p in page_forms[i]["problems"]]

    fields, warnings = _extract_fields(all_w, bounds, checkboxes, page_number=main + 1)
    fields["tax_year"] = FieldValue(value="", confidence="not_found")
    if group.kind == FORM:
        year, year_words, problem = find_tax_year(raw_pages[main][1])
        box = _place(year_words)
        fields["tax_year"] = FieldValue(year, "low" if problem else "high", main + 1 if box else 0, box=box)
        if problem:
            warnings.append(f"tax_year: {problem}")
    else:
        warnings = []       # nothing was read: one reason is clearer than a list of missing items
    warnings = _page_warnings(group, looks, others) + [_form_warning(p) for p in form_problems] + warnings

    partner_name_fv = fields.get("partner_name")
    partnership_name_fv = fields.get("partnership_name")
    partner_ein_fv = fields.get("partner_ein")
    partnership_ein_fv = fields.get("partnership_ein")

    return ExtractionResult(
        source_file=pdf_path,
        partner_name=partner_name_fv.value if isinstance(partner_name_fv, FieldValue) else "",
        partner_ein=partner_ein_fv.value if isinstance(partner_ein_fv, FieldValue) else "",
        partnership_name=partnership_name_fv.value if isinstance(partnership_name_fv, FieldValue) else "",
        partnership_ein=partnership_ein_fv.value if isinstance(partnership_ein_fv, FieldValue) else "",
        tax_year=tax_year,
        vendor=vendor,
        pages_used=page_indices,
        fields=fields,
        warnings=warnings,
        errors=[],
        calibrated=bounds is not None,
        form="1065" if group.kind == FORM else "",
        form_page=main + 1 if group.kind == FORM else 0,
    )


def _mark_uncalibrated(result: ExtractionResult) -> None:
    """Without a calibration file no value was position-checked, so a found
    value is labelled "not_calibrated" instead of claiming "high" confidence.
    not_found and low stay as they are."""
    for fv in result.fields.values():
        items = fv if isinstance(fv, list) else [fv]
        for item in items:
            if isinstance(item, (FieldValue, MultiCodeField)) and item.confidence == "high":
                item.confidence = "not_calibrated"


def _error_result(pdf_path: str, message: str, vendor: str = "unknown",
                  tax_year: str = "unknown") -> ExtractionResult:
    return ExtractionResult(
        source_file=pdf_path, partner_name="", partner_ein="",
        partnership_name="", partnership_ein="", tax_year=tax_year,
        vendor=vendor, pages_used=[], fields={}, warnings=[],
        errors=[message], form="",
    )


def extract_all_k1s(pdf_path: str, config_dir: str = "config") -> list:
    """
    Run all 4 passes on a PDF and return one ExtractionResult per K-1 page group,
    so combined PDFs from a partnership yield every partner.
    Never raises — errors are captured per-result; always returns >= 1 result.
    """
    try:
        with pdfplumber.open(pdf_path) as pdf:
            raw_pages = [(i, pdf.pages[i].extract_words()) for i in range(len(pdf.pages))]
            page_checkboxes = [collect_checkboxes(page) for page in pdf.pages]
            # Values typed into a fillable PDF live in form fields, not page text.
            page_forms = [collect_form_words(page, raw_pages[i][1])
                          for i, page in enumerate(pdf.pages)]
            if has_form(pdf) and not any(f["fields"] or f["problems"] for f in page_forms):
                for form in page_forms:
                    form["problems"].append("this PDF has a form whose fields could not be read")

            looks = {i: page_look(page, raw_pages[i][1] + page_forms[i]["words"])
                     for i, page in enumerate(pdf.pages)}

            # Pass 2: group pages
            groups = group_pages(raw_pages)
            if not groups:
                return [_error_result(pdf_path, "No K-1 pages found in PDF")]

            others = {i: form for i, words in raw_pages if (form := other_form(words))}
            if others and all(group.kind != FORM for group in groups):
                # The whole PDF is another form's K-1 (or several).
                return [replace(_error_result(pdf_path, f"Unsupported form: {form}"), form=form)
                        for form in dict.fromkeys(others.values())]

            results = []
            for group in groups:
                # Pass 1: fingerprint, from the K-1 itself. A cover letter before it
                # has its own date.
                words = raw_pages[group.main_page_index][1]
                vendor = detect_vendor(words)
                # A date on a letter or a scanner's stamp is not the K-1's year.
                tax_year = (find_tax_year(words)[0] if group.kind == FORM else "") or "unknown"
                bounds = load_bounds(tax_year, config_dir=config_dir)
                try:
                    result = _extract_group(pdf_path, raw_pages, group, vendor, tax_year, bounds,
                                            page_checkboxes, page_forms, looks, others)
                except Exception as exc:  # one bad partner must not drop the others
                    result = _error_result(pdf_path, str(exc), vendor=vendor, tax_year=tax_year)
                    result.warnings = _page_warnings(group, looks, others)
                if bounds is None:
                    _mark_uncalibrated(result)
                results.append(result)
            return results

    except Exception as exc:
        return [_error_result(pdf_path, str(exc))]


def extract_k1(pdf_path: str, config_dir: str = "config") -> ExtractionResult:
    """
    Original single-result contract: the first K-1 in the PDF.
    Never raises — errors are captured in ExtractionResult.errors.
    """
    return extract_all_k1s(pdf_path, config_dir=config_dir)[0]
