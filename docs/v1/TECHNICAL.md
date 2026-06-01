# K-1 Extractor — Technical Architecture & How It Works

## 1. Project Overview

### Problem
An accountant processing 100 Schedule K-1 (Form 1065) PDFs per tax season must manually type every field value into Excel. This is slow, error-prone, and does not scale.

### What It Does
K-1 Extractor is a local-only Flask web app that:
1. Accepts batch uploads of K-1 PDFs through a browser UI
2. Extracts every IRS-defined field from each PDF using a 4-pass hybrid extraction engine
3. Lets the accountant preview results, review low-confidence values (highlighted amber), and inline-edit corrections
4. Exports a structured Excel workbook with a wide analysis view, per-partner drill-down sheets, a summary, and a warnings log

Everything runs on `localhost:5000`. No data leaves the machine. No internet connection required after the one-time `pip install`.

---

## 2. Full File/Folder Map

```
data-acc/
├── app.py                         Flask entry point: routes, session store, browser auto-open
├── calibrate.py                   CLI utility: scans sample PDFs to generate config/bounds_YYYY.json
├── requirements.txt               Pinned dependencies: flask, pdfplumber, openpyxl, pytest
│
├── config/
│   └── .gitkeep                   Placeholder; bounds_YYYY.json files live here (not committed)
│
├── extractor/
│   ├── __init__.py                Empty package marker
│   ├── models.py                  Dataclasses: FieldValue, MultiCodeField, ExtractionResult
│   ├── field_map.py               Master field definitions: IRS label text, display name, search direction, section
│   ├── fingerprint.py             Pass 1: detects vendor software and tax year from first-page text
│   ├── page_grouper.py            Pass 2: groups PDF pages into partner units (main + continuation pages)
│   ├── field_extractor.py         Pass 3: label-driven value extraction with two-pass right/below search
│   ├── coordinate_validator.py    Pass 4: checks label coordinates against calibrated bounds, assigns confidence
│   └── orchestrator.py            Ties all 4 passes into extract_k1(pdf_path) → ExtractionResult
│
├── excel/
│   ├── __init__.py                Empty package marker
│   └── workbook_builder.py        build_workbook(results) → openpyxl.Workbook with 4 sheet types
│
├── static/
│   ├── css/app.css                Minimal layout: 4-screen SPA, status badges, amber/green/red cells
│   └── js/app.js                  Upload, polling, preview table render, inline edit, export navigation
│
├── templates/
│   └── index.html                 4 hidden <div> screens; shown/hidden by JS
│
├── tests/
│   ├── conftest.py                make_word() helper + shared word-list fixtures
│   ├── test_models.py             FieldValue, MultiCodeField, ExtractionResult dataclass assertions
│   ├── test_field_map.py          Validates all 40+ field keys exist with required metadata
│   ├── test_fingerprint.py        Vendor detection and tax year regex tests
│   ├── test_page_grouper.py       Page grouping logic: header detection, continuation attachment
│   ├── test_field_extractor.py    Label position, right/below value search, Box 20 code extraction
│   ├── test_coordinate_validator.py  Bounds loading, within/outside/missing field validation
│   ├── test_orchestrator.py       End-to-end extract_k1() with mocked pdfplumber
│   ├── test_workbook_builder.py   Sheet presence, row counts, cell values, warning log
│   └── test_routes.py             Flask route integration tests (upload, status, edit, export)
│
└── docs/
    └── superpowers/
        ├── specs/2026-05-30-k1-extractor-design.md   Original design spec
        └── plans/2026-05-30-k1-extractor.md          TDD implementation plan
```

---

## 3. Extraction Engine Deep Dive

### The 4-Pass Pipeline

Orchestrated by `extract_k1()` in `extractor/orchestrator.py`. Each call processes one PDF and returns one `ExtractionResult`. The function never raises — all errors are caught and surfaced in `ExtractionResult.errors`.

#### Pass 1 — Document Fingerprinting (`extractor/fingerprint.py`)

**Purpose:** Identify the tax preparation software that generated the PDF, and the tax year the K-1 covers. Both drive decisions later in the pipeline.

**How it works:**
- All words from the first page are joined into a single string.
- `detect_vendor()` scans for vendor-specific signature strings: `"Drake Software"` / `"Drake Tax"`, `"UltraTax CS"`, `"ProConnect"`, `"Lacerte"`, `"GoSystem Tax RS"`. First match wins; falls back to `"generic"`.
- `detect_tax_year()` applies `\b(20\d{2})\b` to find the first 4-digit year on page 1. Falls back to `"unknown"`.

**Output:** `vendor` string and `tax_year` string, both stored in `ExtractionResult`.

**Why it matters:** The tax year selects which `config/bounds_YYYY.json` is loaded in Pass 4. If the year is wrong (e.g., `"unknown"`), no calibration file matches and Pass 4 is skipped.

#### Pass 2 — Multi-Page Grouping (`extractor/page_grouper.py`)

**Purpose:** A single K-1 package can span multiple PDF pages. Pass 2 identifies which pages belong to a single partner so the extractor reads all of them as one unit.

**K-1 header detection:** `is_k1_header_page()` counts how many of `["Schedule K-1", "Form 1065", "K-1"]` appear in the page text. Two or more hits = K-1 main page. This threshold avoids false positives on continuation pages that may mention the form name in a header row.

**Grouping algorithm (`group_pages()`):**
- Iterates pages in document order.
- When a K-1 header page is found, a new `PageGroup` starts (its `main_page_index` is set).
- When a non-header page is encountered, it is appended to the current group's `continuation_page_indices`.
- If the PDF starts with a non-header page (edge case), a placeholder group is created with that page as the main index.
- At end-of-file the last group is appended.

**Output:** A list of `PageGroup` named tuples. Each has `main_page_index`, `continuation_page_indices`, `partner_ein`, and `partner_name` (the latter two are rough pass-1-style extractions, not the precise field extraction values — they are used only by the grouper for association logic).

**Current limitation:** The orchestrator always takes `groups[0]` — one PDF = one partner. Multi-partner PDFs are not supported.

#### Pass 3 — Label-Driven Field Extraction (`extractor/field_extractor.py`)

Pass 3 is the core extraction logic. It processes the concatenated word list from all pages in the partner's page group.

**`find_label_position(words, label)`**

Converts both the target label and the word list to lowercase, normalizes Unicode apostrophes/quotes to ASCII (IRS PDFs use curly quotes in labels like "Partner's"), then performs a sliding-window token match: if `label` is N tokens, it looks for any consecutive N words in the page that match exactly. Returns a bounding box dict `{x0, top, x1, bottom, doctop}` for the matched span, or `None` if not found.

**`find_value_right(words, label_bbox)`** — two-pass search

Most K-1 fields have their value to the right of the label (e.g., Box 1, Box 5). However, the IRS form layout renders the value in a form field cell that sits a few points below the printed label text. This two-pass design handles both form-field values and inline text answers:

- **Pass 1 (form-field amounts):** Finds words to the right of `label_bbox.x0` whose vertical center is between 0.5 and 10.0 points from the label center. Must match `_AMOUNT_RE` and not match `_BOX_NUM_RE`. The 0.5 lower bound excludes the label words themselves (which have y_diff ≈ 0). The 10.0 upper bound keeps us below the ~11–18 pt distance to the next box's value row. Sorted by proximity so the closest value wins. Returns immediately if any candidate found.
- **Pass 2 (same-line text):** Finds words strictly to the right of `label_bbox.x1` within ±12pt vertical tolerance. Must contain at least one digit (filters label words and dot leaders). Excludes bare box-number tokens like `"14"`, `"9a"` that appear as the right-column label number on the IRS two-column layout. Returns the leftmost candidate.

**`_AMOUNT_RE` pattern:**
```
^\(\d[\d,]*\)$        # parenthesized negative: (45,230)
|^-?\d{1,3}(,\d{3})+$ # comma-separated: 45,230 or -45,230
|^0$                   # exact zero
```

Critically, this requires thousand-separator commas for numbers ≥ 1,000. This rejects bare section-number strings like `"179"`, `"1250"`, `"1231"` that appear in IRS label text on adjacent rows, which was a real source of false positives before this pattern was tightened.

**`_BOX_NUM_RE` pattern:** `^\d{1,2}[a-c]?$` — matches tokens like `"1"`, `"9a"`, `"14"`. These are the IRS box-number references that appear in the right-column label area and must never be returned as values.

**Dollar-amount validation in orchestrator:** After `find_value_right` returns a raw value, the orchestrator applies `_DOLLAR_VALUE_RE = re.compile(r'^\(?\$?[\d,]+\.?\d*\)?$')` to numeric (non-identity) fields. Values that don't match are set to `not_found`. This is a second filter that catches label fragments that slip through `_AMOUNT_RE`.

**`find_value_below(words, label_bbox)`**

Used for fields where the value appears below the label: `partnership_name`, `partner_name`, `partner_ein`. Finds all words below `label_bbox.bottom` that are horizontally within ±15 points of the label's x0/x1 span. Takes the nearest-top cluster (within 3pt tolerance for same-line grouping), sorts left-to-right, and joins with spaces.

**`extract_box_20_codes(section_words)`**

Box 20 is unique — it contains multiple letter-coded entries (e.g., `"Z  12,000"`, `"AH  3,500"`). This function groups the section words into lines using `_words_to_lines()`, then applies `_BOX20_CODE_RE = re.compile(r"^([A-Z]{1,2})\s+([\d,.()\- ]+)")` to each line. Returns a list of `{code, value}` dicts. The orchestrator wraps these into `MultiCodeField` objects with `confidence="high"`.

**Deduplication pass (orchestrator):**

After all fields are extracted, the orchestrator runs a dedup check over consecutive numeric fields. If two adjacent fields (by FIELD_MAP order) have the same non-empty dollar value, the one whose label appears lower on the page (higher y-coordinate) is likely a bleed-through from the row above it. That field is cleared to `not_found` and any `low_confidence` warning for it is removed. This handles a real IRS K-1 rendering artifact where value text from one box visually overlaps with the adjacent box's extraction zone.

#### Pass 4 — Coordinate Validation (`extractor/coordinate_validator.py`)

**Purpose:** Confirm that the label found in Pass 3 is actually in the expected position on the page. Catches cases where a generic label text (e.g., `"Royalties"`) is found in a page footer or supplemental section rather than the actual Box 7 location.

**How it works:**

`validate_coordinate(field_key, x, y, page, bounds)` checks whether the label's `x0` and `top` values fall within the stored `{x_min, x_max, y_min, y_max}` for that field on that page number. Returns `"high"` if inside bounds, `"low"` otherwise.

`load_bounds(tax_year, config_dir)` reads `config/bounds_{tax_year}.json`. Returns `None` if the file does not exist.

**No-calibration fallback:** When `bounds is None`, the orchestrator sets `confidence = "high"` for all extracted values and sets `calibrated = False` on the `ExtractionResult`. No `low_confidence` warnings are emitted. The Summary sheet shows a note row explaining that no calibration file was found.

**Warning semantics (as of the current codebase):**
- `not_found` fields → stored in `FieldValue.confidence`, never added to `warnings` list
- `low_confidence` fields → added as `"low_confidence: {field_key}"` to `warnings` list (only when bounds exist and value was extracted)
- `deduplicated` fields → silently cleared, removed from warnings list

### How `field_map.py` Works

Each entry in `FIELD_MAP` is a dict with four keys:

| Key | Type | Purpose |
|---|---|---|
| `label` | str | Exact IRS form label text used for `find_label_position()` token matching |
| `display_name` | str | Human-readable column header used in Excel sheets |
| `section` | str | IRS section grouping (must be in `SECTIONS_ORDER`) |
| `search_direction` | str | `"right"` or `"below"` — which search function to call |
| `multi_code` | bool | Optional; `True` for Box 20 and other multi-entry fields |

`BOX_20_CODES` maps letter codes (`"Z"`, `"AH"`, etc.) to their IRS description strings. Not currently used in extraction logic — it's a reference dictionary for potential future use in the Warnings sheet or UI tooltips.

`SECTIONS_ORDER` is the ordered list of section names that controls the rendering order in per-partner Excel sheets.

### How `calibrate.py` Generates `bounds_YYYY.json`

**When to run:** Once per new tax year, or whenever you receive PDFs from a vendor not previously seen. Never needed during normal operation.

**How to run:**
```
python calibrate.py <folder_of_verified_pdfs> <tax_year>
```
Example: `python calibrate.py samples/2024 2024`

**What it does:**
1. Finds all PDFs in `samples_dir`.
2. For each PDF, runs Pass 2 (page grouping) and collects all words from the first group.
3. For each field in `FIELD_MAP`, calls `find_label_position()` to get the label's bounding box.
4. Accumulates all x0 and top values across all sample PDFs.
5. Computes the min/max range across samples, then pads by ±20 points.
6. Writes `config/bounds_{tax_year}.json`.

**Output structure:**
```json
{
  "tax_year": "2024",
  "vendor": "generic",
  "fields": {
    "box_1": { "page": 1, "x_min": 16, "x_max": 56, "y_min": 125, "y_max": 165 },
    ...
  }
}
```

**Quality note:** The more sample PDFs you provide (ideally from different vendors), the wider and more forgiving the bounds. With a single sample PDF, the bounds may be too tight and produce false `low_confidence` results on slightly different form layouts.

---

## 4. Flask API Routes

All routes are in `app.py`. Session state is stored in the module-level `_sessions` dict, keyed by a UUID stored in the Flask session cookie. Each session has four sub-dicts: `uploads`, `results`, `corrections`, `status`.

| Route | Method | Input | Output |
|---|---|---|---|
| `GET /` | — | — | Renders `templates/index.html` |
| `POST /reset` | — | — | Clears all session state (uploads, results, status, corrections); returns `{"ok": true}` |
| `POST /upload` | multipart/form-data `files` | One or more PDF files | `{"file_ids": [...]}` — each file gets a UUID; saved to `tempfile.mkdtemp()` |
| `POST /extract` | JSON `{"file_ids": [...]}` | List of file IDs from /upload | `{"ok": true}` immediately; extraction runs in a background `threading.Thread` |
| `GET /status` | — | — | `{file_id: status_string, ...}` where status is one of `"pending"`, `"extracting"`, `"done"`, `"warning"`, `"error"` |
| `GET /preview` | — | — | JSON array of all extraction result dicts (serialized `ExtractionResult` objects) |
| `POST /edit` | JSON `{"file_id", "field_key", "value", ["code"]}` | — | Updates `result["fields"][field_key]["value"]` in session; sets `corrected: true`; returns `{"ok": true}` |
| `GET /export` | — | — | Streams `k1_export.xlsx` as `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` attachment |

**Session state flow:**
1. `/upload` → writes to `data["uploads"]`, sets `data["status"][fid] = "pending"`
2. `/extract` → background thread updates `data["status"]` to `"extracting"`, then writes to `data["results"]` and sets final status
3. `/status` → frontend polls this every 1 second until all statuses are non-pending/extracting
4. `/preview` → returns `data["results"].values()`
5. `/edit` → mutates in-memory result dict (corrected values flow into export)
6. `/export` → reads `data["results"]`, calls `_dict_to_result()` to reconstruct objects, builds workbook

**Serialization:** `_result_to_dict()` converts `ExtractionResult` to a plain JSON-serializable dict. `_dict_to_result()` reconstructs it in reverse. List fields (Box 20 multi-code) are serialized as `[{code, value, confidence, corrected}]`.

**Secret key:** `app.secret_key = os.environ.get("FLASK_SECRET", os.urandom(24))` — random per process start; sessions are invalidated on server restart.

---

## 5. Excel Output

Built by `build_workbook(results)` in `excel/workbook_builder.py`. Uses openpyxl with no external styles file.

### Sheet 1 — Analysis

Wide analytical view: one row per partner, one column per field.

**Columns:** Partner Name, Partner EIN, Partnership Name, Partnership EIN, Tax Year, then all fields from `FIELD_MAP` in definition order — except the 4 identity fields (partnership_name, partnership_ein, partner_name, partner_ein) which are already in the first 5 columns and skipped in the field loop (`_ANALYSIS_SKIP_KEYS`).

**Column headers:** `display_name` from `FIELD_MAP` (human-readable, e.g., `"Box 1: Ordinary Business Income (Loss)"`).

**Row fill:** Entire row colored green (clean), amber (any warnings), or red (any errors). Row 1 is bold header, no fill.

**Multi-code fields (Box 20):** Rendered as a single cell, semicolon-delimited: `"Z=12,000; AH=3,500"`.

**Not-found fields:** Displayed as `"—"`.

### Sheet 2 — Summary

One row per partner. Columns: Partner Name, Partner EIN, Partnership Name, Tax Year, Warnings, Errors.

**Warning count:** `len(result.warnings)` — counts only `low_confidence` entries (not `not_found`, not `deduplicated`, as of current implementation).

**Row fill:** Same green/amber/red logic as Analysis.

**Calibration note row:** When `calibrated = False` for all results, row 1 is a merged A1:F1 italic note: `"Note: Running without calibration file — all extracted values shown as high confidence..."`. The header and data rows start at row 2.

**Note on `calibrated` detection in `build_workbook()`:**
```python
calibrated = not results or all(getattr(r, "calibrated", True) for r in results)
```
Shows the note only when all results are uncalibrated (or results is empty).

### Sheets 3 to N — Per-Partner Drill-Down

One sheet per partner, named by `result.partner_name` (or filename fallback), truncated to 28 chars to leave room for dedup suffix (Excel's sheet name limit is 31 chars). Duplicate names get ` (1)`, ` (2)` suffixes. `_INVALID_SHEET_RE` strips characters Excel prohibits (`[\\/:?*\[\]]`).

**Layout:** Two columns: Field, Value. Sections render as bold section-header rows (e.g., `── Income / Loss ──`). Each field in a section is one row.

**Box 20:** Each code gets its own row labeled `"  Box 20 Code Z"`, `"  Box 20 Code AH"`, etc.

**Amber highlighting:** `FieldValue.confidence == "low"` → value cell gets `_AMBER` fill. Not-found fields show `"—"` with no fill.

### Last Sheet — Warnings

Lists all warnings and errors across all results.

**Columns:** Source File (basename only, not full path), Field, Issue.

**Warning rows:** `[filename, "low_confidence: box_14", ""]`

**Error rows:** `[filename, "ERROR", error_message]` — error message cell gets `_RED` fill.

### Color Constants

```python
_AMBER = PatternFill("solid", fgColor="FFD966")   # amber — low confidence
_GREEN = PatternFill("solid", fgColor="C6EFCE")   # green — clean
_RED   = PatternFill("solid", fgColor="FFC7CE")   # red — error
```

---

## 6. Known Limitations

**PDF type:** Works only on digitally generated PDFs (Drake, UltraTax, ProConnect, Lacerte, GoSystem). Scanned/image PDFs return blank fields because pdfplumber cannot extract text from images.

**One partner per PDF:** The orchestrator uses `groups[0]` only. A PDF containing multiple partners' K-1s will extract only the first. This is intentional for the current use case (one K-1 per file from a tax software export).

**No temp file cleanup:** `tempfile.mkdtemp()` creates a new directory per upload but there is no cleanup call. On long-running use, temp directories accumulate. Manual cleanup via OS temp folder is required.

**In-memory sessions:** All session data lives in the `_sessions` module dict. Restarting the server loses all in-progress work. The downloaded Excel is the only persistent artifact.

**Single-process concurrency:** The Flask development server is single-process. Two browser tabs sharing a session UUID will share state, which can produce race conditions. Multiple simultaneous users are not supported.

**Calibration coverage:** Coordinate bounds are vendor-agnostic (marked `"vendor": "generic"` in the output JSON). A label that appears at a different position in UltraTax vs. Drake may trigger false `low_confidence` warnings even when the value is correct. More calibration samples → more accurate bounds.

**Box 20 continuation pages:** The Box 20 extractor uses `doctop` (document-level y-coordinate) to slice words below the "Other information" label. This works correctly for multi-page PDFs. If the Box 20 section wraps across multiple continuation pages, all codes should still be found.

**`_AMOUNT_RE` strictness:** Values like `$45230` (no commas) are rejected as not-matching. This is intentional to block section-number false positives, but some vendors may format values without thousand-separator commas.

**Tax year detection is greedy:** `\b(20\d{2})\b` takes the first 4-digit year found on page 1. If the form header includes a prior year reference (e.g., "amended 2023 return"), it will fingerprint as 2023 and load the wrong bounds file.

---

## 7. How to Extend

### Adding a New Field

1. Add a new entry to `FIELD_MAP` in `extractor/field_map.py`:
   - `label`: must be the exact label text from the IRS PDF (check with pdfplumber's debug output or `pdf.pages[0].extract_words()`)
   - `display_name`: what you want shown in Excel column headers
   - `section`: must be an existing value in `SECTIONS_ORDER`, or add a new section to that list
   - `search_direction`: `"right"` for most fields; `"below"` for multi-line text blocks
2. If the field has sub-codes (like Box 20), set `"multi_code": True` and add handling in the orchestrator's `_extract_fields()` loop.
3. If the new field needs to be excluded from the duplicate-column check in the Analysis sheet, add it to `_ANALYSIS_SKIP_KEYS` in `workbook_builder.py`.
4. Re-run `calibrate.py` on a fresh set of sample PDFs to add the new field to the bounds config.
5. Add tests in `tests/test_field_map.py` (field key present check) and `tests/test_field_extractor.py` if the extraction logic differs.

### Supporting a New Tax Year

1. Collect a set of verified K-1 PDFs for the new year (minimum 3–5, ideally 10+).
2. Run `python calibrate.py <samples_dir> <new_year>` — this generates `config/bounds_<new_year>.json`.
3. Test by processing a known-good PDF and checking that all fields return `confidence = "high"`.
4. If IRS changed any label text between years, update `FIELD_MAP["label"]` for affected fields and re-calibrate.

### Adding OCR for Scanned PDFs (Future)

The cleanest insertion point is in `orchestrator.py`, before Pass 3. If pdfplumber returns fewer than N words for a page (indicating an image-only page), fall back to an OCR engine (pytesseract or AWS Textract). The OCR output would need to be converted into the same pdfplumber word dict format (`{text, x0, top, x1, bottom, doctop}`) so that Passes 3 and 4 can consume it unchanged.

Key considerations:
- pytesseract requires Tesseract to be installed system-wide (complicates packaging).
- AWS Textract is accurate but violates the "no external API" constraint.
- A practical middle path: use `pdf2image` + pytesseract for local OCR. Output coordinates from pytesseract are in a different scale than pdfplumber (pixels vs. points) and would need normalization.
- Coordinate validation bounds would need to be recalibrated on OCR-derived coordinates.

### Packaging as a .exe (Future)

The spec calls out PyInstaller as the planned packaging path but flags it as non-trivial. Key issues to solve:
- Flask's `render_template` needs `templates/` included in the PyInstaller bundle (`--add-data templates:templates`).
- `static/` files need the same treatment.
- pdfplumber has native dependencies (pdfminer, Pillow); confirm these survive packaging.
- `config/` must be writable at runtime (for `calibrate.py` output) — use `sys._MEIPASS` to find bundled assets but write config to a user-writable path.
