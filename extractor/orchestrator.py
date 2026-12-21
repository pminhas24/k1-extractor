import re
import pdfplumber

from extractor.models import ExtractionResult, FieldValue, MultiCodeField
from extractor.field_map import FIELD_MAP
from extractor.fingerprint import detect_vendor, detect_tax_year
from extractor.page_grouper import group_pages
from extractor.checkboxes import collect_checkboxes
from extractor.field_extractor import (
    find_field_label,
    read_item_g,
    find_value_right,
    find_value_below,
    extract_multi_code_pairs,
)
from extractor.coordinate_validator import load_bounds, validate_coordinate

# Valid dollar-amount pattern (user-specified).  Applied to every numeric field after
# extraction so that non-amount strings that slip through Pass 2 ("K-3", "K1", etc.)
# are treated as empty rather than surfaced as values.
_DOLLAR_VALUE_RE = re.compile(r'^\(?\$?[\d,]+\.?\d*\)?$')

# Fields whose values are identifiers or free text — dollar validation is skipped for these.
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


def _extract_fields(all_words: list, bounds: dict | None, checkboxes: dict | None = None) -> tuple:
    """Run Pass 3 + Pass 4 over all words. Returns (fields_dict, warnings_list).

    checkboxes: optional checkbox evidence (extractor.checkboxes) for the same
    page group, used for checkbox-answered items such as 2025 Item G.
    """
    fields = {}
    warnings = []
    label_y_map: dict = {}   # field_key -> label mid-y; used for dedup after the main loop

    # Locate every field's label position first. Multi-code sections need to know
    # where the NEXT field's label sits (in any order) so codes never bleed past it.
    label_bboxes = {
        field_key: find_field_label(all_words, field_def)
        for field_key, field_def in FIELD_MAP.items()
    }
    # 2025 Item G: checkboxes instead of text. None means no Item G row on this
    # page group, so partner_type falls back to the legacy Item H text label.
    item_g = read_item_g(all_words, checkboxes)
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
    # doctop (document-level y) is used, not page-local `top`, so multi-page PDFs are
    # handled correctly — `top` resets to ~0 on each page.
    all_label_doctops = sorted(
        bbox.get("doctop", bbox["bottom"])
        for bbox in label_bboxes.values() if bbox is not None
    )

    for field_key, field_def in FIELD_MAP.items():
        direction = field_def["search_direction"]
        is_multi = field_def.get("multi_code", False)

        label_bbox = label_bboxes[field_key]
        if label_bbox is None:
            fields[field_key] = FieldValue(value="", confidence="not_found")
            continue

        label_y_map[field_key] = (label_bbox["top"] + label_bbox["bottom"]) / 2

        if field_key == "partner_type" and item_g is not None:
            if item_g["status"] == "checked":
                fields[field_key] = FieldValue(
                    value=item_g["value"],
                    confidence=_confidence(field_key, label_bbox, bounds, warnings),
                )
            else:
                fields[field_key] = FieldValue(value="", confidence="low")
                warnings.append(_ITEM_G_WARNINGS[item_g["status"]])
            continue

        if is_multi:
            # Bound the section to [this label, next label found anywhere on the
            # page) so one box's codes never leak into the following box.
            label_doctop = label_bbox.get("doctop", label_bbox["bottom"])
            later_doctops = [d for d in all_label_doctops if d > label_doctop]
            section_end = min(later_doctops) if later_doctops else float("inf")
            section_words = [
                w for w in all_words
                if label_doctop < w.get("doctop", w["top"]) < section_end
            ]
            codes = extract_multi_code_pairs(section_words)
            fields[field_key] = [
                MultiCodeField(code=c["code"], value=c["value"], confidence="high")
                for c in codes
            ]
            continue

        if direction == "right":
            value_type = "text" if field_key in _NON_AMOUNT_FIELDS else "amount"
            other_label_word_ids = {
                wid for k, ids in label_word_ids_by_field.items() if k != field_key
                for wid in ids
            }
            raw_value = find_value_right(
                all_words, label_bbox, value_type=value_type,
                exclude_word_ids=other_label_word_ids,
            )
        else:
            raw_value = find_value_below(all_words, label_bbox)

        if not raw_value:
            fields[field_key] = FieldValue(value="", confidence="not_found")
            continue

        # Reject values that don't look like dollar amounts for numeric fields.
        # This catches label fragments ("K-3", "K1") that slip through Pass 2.
        if field_key not in _NON_AMOUNT_FIELDS and not _DOLLAR_VALUE_RE.match(raw_value):
            fields[field_key] = FieldValue(value="", confidence="not_found")
            continue

        confidence = _confidence(field_key, label_bbox, bounds, warnings)

        fields[field_key] = FieldValue(value=raw_value, confidence=confidence)

    # Deduplication pass: when the same dollar amount appears in two consecutive
    # numeric fields, the earlier field (higher on the page) is the true owner;
    # the later field received a bleed-through value and should be cleared.
    ordered_keys = list(FIELD_MAP.keys())
    for i in range(len(ordered_keys) - 1):
        k1, k2 = ordered_keys[i], ordered_keys[i + 1]
        if k1 in _NON_AMOUNT_FIELDS or k2 in _NON_AMOUNT_FIELDS:
            continue
        fv1, fv2 = fields.get(k1), fields.get(k2)
        # "0" is excluded from dedup: it's an extremely common legitimate value
        # across many unrelated boxes, unlike a specific nonzero dollar amount
        # repeating by coincidence, which is what this pass exists to catch.
        if not (isinstance(fv1, FieldValue) and fv1.value
                and isinstance(fv2, FieldValue) and fv2.value
                and fv1.value == fv2.value
                and fv1.value != "0"):
            continue
        if k1 not in label_y_map or k2 not in label_y_map:
            continue
        # Whichever field has the HIGHER (smaller y value) label is the true owner.
        if label_y_map[k1] <= label_y_map[k2]:
            fields[k2] = FieldValue(value="", confidence="not_found")
            warnings[:] = [w for w in warnings if w != f"low_confidence: {k2}"]
        else:
            fields[k1] = FieldValue(value="", confidence="not_found")
            warnings[:] = [w for w in warnings if w != f"low_confidence: {k1}"]

    # Identity fields should never come back not_found on a real K-1; flag it
    # rather than letting it look identical to a legitimately-blank box amount.
    for field_key in _REQUIRED_FIELDS:
        fv = fields.get(field_key)
        if isinstance(fv, FieldValue) and fv.confidence == "not_found":
            warnings.append(f"not_found: {field_key} (expected on every K-1)")

    return fields, warnings


def _extract_group(pdf_path, raw_pages, group, vendor, tax_year, bounds,
                   page_checkboxes=None) -> ExtractionResult:
    """Run Pass 3 + 4 over one page group's words only (no cross-partner bleed)."""
    page_indices = [group.main_page_index] + group.continuation_page_indices

    all_w = []
    checkboxes = {"boxes": [], "marks": []}
    for idx in page_indices:
        all_w.extend(raw_pages[idx][1])
        if page_checkboxes is not None:
            checkboxes["boxes"].extend(page_checkboxes[idx]["boxes"])
            checkboxes["marks"].extend(page_checkboxes[idx]["marks"])

    fields, warnings = _extract_fields(all_w, bounds, checkboxes)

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
        errors=[message],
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

            # Pass 1: fingerprint (document-level: vendor banner and year are per-file)
            first_page_words = raw_pages[0][1] if raw_pages else []
            vendor = detect_vendor(first_page_words)
            tax_year = detect_tax_year(first_page_words)

            # Pass 2: group pages
            groups = group_pages(raw_pages)
            if not groups:
                return [_error_result(pdf_path, "No K-1 pages found in PDF",
                                      vendor=vendor, tax_year=tax_year)]

            bounds = load_bounds(tax_year, config_dir=config_dir)

            results = []
            for group in groups:
                try:
                    results.append(
                        _extract_group(pdf_path, raw_pages, group, vendor, tax_year, bounds,
                                       page_checkboxes)
                    )
                except Exception as exc:  # one bad partner must not drop the others
                    results.append(_error_result(pdf_path, str(exc),
                                                 vendor=vendor, tax_year=tax_year))

            if bounds is None:
                for result in results:
                    _mark_uncalibrated(result)
            return results

    except Exception as exc:
        return [_error_result(pdf_path, str(exc))]


def extract_k1(pdf_path: str, config_dir: str = "config") -> ExtractionResult:
    """
    Original single-result contract: the first K-1 in the PDF.
    Never raises — errors are captured in ExtractionResult.errors.
    """
    return extract_all_k1s(pdf_path, config_dir=config_dir)[0]
