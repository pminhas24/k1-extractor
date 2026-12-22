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

Everything runs on `127.0.0.1` (port 5000, or the next free port if 5000 is busy). No data leaves the machine. It ships two ways:

- **Windows app:** a single-file `K1Extractor.exe` built with PyInstaller from `k1_extractor.spec`. No Python or internet needed. CI builds it on every push and pull request (see Section 7, "Packaging as a .exe").
- **From source:** `pip install -r requirements.txt` once, then `python app.py`. No internet needed after that.

---

## 2. Full File/Folder Map

```
k1-extractor/
├── app.py                         Flask entry point: routes, session store, free-port pick, browser auto-open
├── calibrate.py                   CLI utility: scans sample PDFs to generate config/bounds_YYYY.json
├── k1_extractor.spec              PyInstaller spec for the Windows exe (build-only; PyInstaller is not in requirements.txt)
├── requirements.txt               Pinned dependencies: flask, pdfplumber, openpyxl, pytest
├── README.md                      Short overview, quick start, test and build commands
├── .github/workflows/ci.yml       CI: runs the tests, builds K1Extractor.exe as an artifact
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
│   ├── field_extractor.py         Pass 3: label-driven value extraction, multi-code pairs, Item G checkbox reader
│   ├── checkboxes.py              Collects checkbox evidence (widgets, drawn boxes, check marks) per page
│   ├── identity.py                Item B/E/F areas, SSN/EIN shapes, address detection
│   ├── form_fields.py             Reads values typed into a fillable PDF's text fields
│   ├── coordinate_validator.py    Pass 4: checks label coordinates against calibrated bounds, assigns confidence
│   └── orchestrator.py            Ties all 4 passes into extract_all_k1s(pdf_path) → [ExtractionResult, ...]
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
│   ├── pdfs/                      Synthetic fixture PDFs + generate_fixtures.py (stdlib-only generator)
│   ├── test_e2e_fixtures.py       Real fixture PDFs through the real extractor, exact values
│   ├── test_multi_partner.py      Multi-partner PDFs: one result per partner, routes and Excel
│   ├── test_multi_code_extraction.py  Boxes 11/13/14/15/17/18/19/20 code/value pairs, section bounding
│   ├── test_partner_type_item_g.py    2025 Item G checkboxes, including the IRS form in tests/pdfs/
│   ├── test_part3_placement.py    Amounts land in their own boxes on the 2025 form; column limits
│   ├── test_small_amounts.py      Printed $1 to $23 against box numbers
│   ├── test_identity_fields.py    Names and SSN/TIN: long, blank, masked, address only
│   ├── test_fillable_forms.py     Fillable PDFs that were not flattened
│   ├── test_excel_numbers.py      Amounts are numeric cells, identifiers are text
│   ├── test_click_away_edits.py   Preview edits: only real changes are saved
│   ├── js_app.py, js/run_app.js   Run the real app.js under Node, if Node is installed
│   ├── test_not_calibrated.py     "Not calibrated" labelling in results, app and Excel
│   ├── test_zero_value_bug.py     Zero values are never treated as missing
│   ├── test_calibrate.py          calibrate.py produces usable bounds
│   ├── test_port_selection.py     Free-port fallback
│   ├── test_models.py             FieldValue, MultiCodeField, ExtractionResult dataclass assertions
│   ├── test_field_map.py          Validates all 40+ field keys exist with required metadata
│   ├── test_fingerprint.py        Vendor detection and tax year regex tests
│   ├── test_page_grouper.py       Page grouping logic: header detection, continuation attachment
│   ├── test_field_extractor.py    Label position, right/below value search, Box 20 code extraction
│   ├── test_coordinate_validator.py  Bounds loading, within/outside/missing field validation
│   ├── test_orchestrator.py       extract_k1() with mocked pdfplumber, calibrated and uncalibrated
│   ├── test_workbook_builder.py   Sheet presence, row counts, cell values, warning log
│   └── test_routes.py             Flask route integration tests (upload, status, edit, export)
│
└── docs/
    ├── v1/                        USER_GUIDE.md, TECHNICAL.md (this file), SECURITY.md
    └── superpowers/
        ├── specs/2026-05-30-k1-extractor-design.md   Original design spec
        └── plans/2026-05-30-k1-extractor.md          TDD implementation plan
```

---

## 3. Extraction Engine Deep Dive

### The 4-Pass Pipeline

Orchestrated by `extract_all_k1s()` in `extractor/orchestrator.py`. Each call processes one PDF and returns **one `ExtractionResult` per partner** (per page group), always at least one. `extract_k1()` keeps the original single-result contract and returns the first. Neither function raises — errors are caught per partner and surfaced in `ExtractionResult.errors`, so one bad partner never drops the others.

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

**Multi-partner PDFs are supported.** The orchestrator extracts every group, and each partner's fields are read only from that partner's own pages (no cross-partner label bleed). In the app, a single-partner file keeps its upload id as the result key; a multi-partner file gets `fid:1`, `fid:2`, … so each row can be edited on its own, and `/status` shows the worst status among that file's partners (error > warning > done).

#### Pass 3 — Label-Driven Field Extraction (`extractor/field_extractor.py`)

Pass 3 is the core extraction logic. It processes the concatenated word list from all pages in the partner's page group.

**`find_label_position(words, label)`**

Converts both the target label and the word list to lowercase, normalizes Unicode apostrophes/quotes to ASCII (IRS PDFs use curly quotes in labels like "Partner's"), then performs a sliding-window token match: if `label` is N tokens, it looks for any consecutive N words in the page that match exactly. Returns a bounding box dict `{x0, top, x1, bottom, doctop}` for the matched span, or `None` if not found.

**Amount fields — `place_amounts()` with column limits**

On the 2025 IRS form each amount is printed in a field box just **below** its label (about 11 pt lower), and Part III has two columns side by side. Every amount word is given to exactly one label:

1. **Column:** only labels whose column holds the word count. A label's column runs from its left edge to the next column start on its right: the left edge of a `box_*` label, or the box number printed just left of one (the "14" before "Self-employment earnings (loss)"). Nothing else starts a column: not other labels, and not stray numbers such as an Item J `20 %`, so the capital account and liabilities keep their full width. `column_right_limits()` computes this.
2. **Owner:** the label on the same line to the word's left (centres within 4 pt), or else the nearest label above it whose centre is 4–20 pt higher.
3. **Never guess:** a box that gets one amount takes it; a box that gets two different amounts is left blank with confidence `low` and a warning listing both. Item K1 liabilities work the same way: an ending amount alone is read, but any amount in the Beginning column, alone or with an ending amount, leaves the liability blank with a warning (`beginning_column_words()`). Amount words that fit no label are left unplaced.

Label words ("179" in "Section 179 deduction"), box numbers and check marks are never amounts. A bare 1–23 is a box number when that box's own label follows it (`not_amount_numbers()`); inside a box's amount area it is an amount. `5 STMT`, `See Statement 3` or a possible page number can't be told apart, so it is treated as doubtful. If it could be either (`doubtful_small_numbers()`), the box is left blank with a warning, unless a clear amount stands next to it. Since each word has one owner, the old "same amount in adjacent boxes" dedup pass is gone, so Box 1 and Box 14 can share an amount.

`AMOUNT_RE` accepts what forms print: `250`, `12000`, `1,234`, `1,234.56`, `(1,234)`, `-250`, `$1,234`, `0`. Parentheses must balance.

When a label's text appears more than once (on the 2025 form "Credits" is also in the Part III title), `find_field_label()` prefers the occurrence printed right after a box number.

**`find_value_right(words, label_bbox)`** — text fields

Text fields (EINs, entity type, names) use the same-line search: words strictly to the right of `label_bbox.x1` on the nearest row, joined left to right, excluding bare box-number tokens and words that belong to other fields' labels. The same column limit applies, so a Part III amount can't be read as the partnership EIN. (Its older amount mode is kept for compatibility but no longer used by the orchestrator.)

**`text_lines_below(words, label_bbox, right_limit)`**

Used for the answers printed below their label: `partnership_name`, `partner_name`, `partner_ein`. Returns the lines under the label. Each line runs to its own end, not the label's, but never past the column where Part III starts. A name that runs on past that point is cut there, with confidence `low` and a warning.

`identity.py` decides what may be read there:

- **Item area:** `item_area_bottom()` ends the area at the next lettered item, or box, capital or liability label, so a blank item never returns another item's label.
- **SSN/TIN:** `find_tin()` accepts only an SSN or EIN, with dashes, spaces or neither, including masked ones such as `***-**-1234`. Any other text gives a blank value and a warning.
- **Names:** if the first line looks like an address (`looks_like_address()`), the name is left blank with a warning quoting it.

**`extract_multi_code_pairs(section_words)`**

Boxes 11, 13, 14, 15, 17, 18, 19 and 20 contain multiple letter-coded entries (e.g., `"Z  12,000"`, `"AH  3,500"`). This function groups the section words into lines using `_words_to_lines()`, then applies `_MULTI_CODE_RE = re.compile(r"^([A-Z]{1,2})\s+([\d,.()\- ]+)")` to each line. Returns a list of `{code, value}` dicts, which the orchestrator wraps into `MultiCodeField` objects. Each section is bounded to its own column (from 30 pt left of its label, where the code box sits, to the next column) and from its label down to the next label or box number in that column, so codes never leak into the next box or across Part III's columns. `extract_multi_code_section()` also returns amounts found on a line with no code letter; the orchestrator never guesses a code for them and warns instead, naming the amount.

**Item G — partner type on the 2025 form (`read_item_g`, `checkboxes.py`)**

On the 2025 K-1 the general/limited partner question is Item G, answered with two checkboxes ("General partner or LLC member-manager" / "Limited partner or other LLC member"), so there is no text value to read. `extractor/checkboxes.py` collects checkbox evidence per page using pdfplumber only: checkbox form-field widgets and their on/off appearance state, small drawn squares (filled dark = checked), check glyphs (`X`, `✓`, ZapfDingbats/Wingdings characters) and short strokes drawn inside a box. `read_item_g()` finds the Item G row, looks just left of each option's text, and returns:

| Evidence | Result |
|---|---|
| Exactly one box marked | That option's text, with normal confidence |
| Neither box marked | Empty value, confidence `low`, warning "neither checkbox is marked" |
| Both boxes marked | Empty value, confidence `low`, warning "both checkboxes appear marked" |
| No boxes or marks found | Empty value, confidence `low`, warning "could not be read reliably" |

It never guesses. A plain `X` character only counts as a mark when it sits inside a box, so letters in nearby words can't tick a box. When the page has no Item G row (older layouts), `partner_type` falls back to the old `"H General partner or LLC"` text label kept in `legacy_labels`.

**Fillable PDFs that were not flattened (`form_fields.py`)**

A fillable K-1 that was filled in and simply saved keeps its values in form fields, which `extract_words()` does not return. `collect_form_words()` reads each filled text or choice field from pdfplumber's `page.annots` (including values inherited from a parent field) and turns it into words placed at the field's own position, so the same label and column rules decide which box a value belongs to. Typed words differ from printed ones in a few ways:

- They are never labels, box numbers or check marks, so a typed `20` in Box 5 is $20.
- Their column is decided by the middle of their field box.
- A value that is also printed inside its box is not read twice. Hidden fields are ignored.
- Text that is not one clear amount (`SEE STMT`), or a code with no amount, leaves the box blank with a warning quoting it.

A filled field never just disappears: a field or page of fields that can't be read, and a typed dollar amount outside every box the app reads (such as Box 21), each give a `form_fields:` warning.

#### Pass 4 — Coordinate Validation (`extractor/coordinate_validator.py`)

**Purpose:** Confirm that the label found in Pass 3 is actually in the expected position on the page. Catches cases where a generic label text (e.g., `"Royalties"`) is found in a page footer or supplemental section rather than the actual Box 7 location.

**How it works:**

`validate_coordinate(field_key, x, y, page, bounds)` checks whether the label's `x0` and `top` values fall within the stored `{x_min, x_max, y_min, y_max}` for that field on that page number. Returns `"high"` if inside bounds, `"low"` otherwise.

`load_bounds(tax_year, config_dir)` reads `config/bounds_{tax_year}.json`. Returns `None` if the file does not exist.

**No-calibration fallback:** When `bounds is None`, nothing has been position-checked. Found values are labelled `confidence = "not_calibrated"` (not `"high"`), `not_found` and `low` stay as they are, and `calibrated = False` is set on the `ExtractionResult` and kept through `/preview` so `/export` can label it. No `low_confidence` warnings are emitted. The app shows a "Not calibrated" banner, and the Excel Summary sheet starts with a "Not calibrated" note.

**Warning semantics (as of the current codebase):**
- `not_found` fields → stored in `FieldValue.confidence`; only the identity fields (partnership/partner name and EIN, partner type, entity type) also add `"not_found: {field_key} (expected on every K-1)"`
- `low_confidence` fields → added as `"low_confidence: {field_key}"` to `warnings` list (only when bounds exist and value was extracted)
- Item G that can't be decided → `"partner_type: Item G ..."` with a plain-language instruction
- A box with more than one amount → `"{field_key}: found more than one amount ..."`
- A multi-code amount with no code letter → `"{field_key}: found 31,950 with no code letter ..."`
- Typed text that isn't an amount → `"{field_key}: found "SEE STMT", which is not one clear amount ..."`
- Form fields that can't be read, or typed amounts no box claims → `"form_fields: ..."`

Correcting a field by hand (`/edit`) removes that field's own warnings.

Warnings are listed in the app under the preview table ("Check these by hand") and on the Excel Warnings sheet.

### How `field_map.py` Works

Each entry in `FIELD_MAP` is a dict with these keys:

| Key | Type | Purpose |
|---|---|---|
| `label` | str | Exact IRS form label text used for `find_label_position()` token matching |
| `display_name` | str | Human-readable column header used in Excel sheets |
| `section` | str | IRS section grouping (must be in `SECTIONS_ORDER`) |
| `search_direction` | str | `"right"` or `"below"` — which search function to call |
| `multi_code` | bool | Optional; `True` for boxes 11, 13, 14, 15, 17, 18, 19, 20 |
| `legacy_labels` | list | Optional; older label texts tried when `label` isn't found (e.g. Item H for partner type) |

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
3. For each field in `FIELD_MAP`, calls `find_field_label()` (the label, then any `legacy_labels`) to get the label's bounding box.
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
| `GET /preview` | — | — | JSON array of all extraction result dicts (serialized `ExtractionResult` objects), each with its `file_id`, `warnings` and `calibrated` |
| `POST /edit` | JSON `{"file_id", "field_key", "value", ["code"]}` | — | Updates the field in session and sets `corrected: true`. Multi-code fields need `code` (400 without it; an unknown code is added). Unknown `file_id` or `field_key` → 404. The blank placeholder `—` is refused (400). The preview only posts when the text really changed, and for multi-code cells only the codes that changed |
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

**Multi-code fields (boxes 11, 13, 14, 15, 17, 18, 19, 20):** Rendered as a single cell, semicolon-delimited: `"Z=12,000; AH=3,500"`. This one cell holds several amounts, so it is text; the partner sheets have each code as its own number.

**Amounts:** Written as real numbers by `_write_amount()` with the format `#,##0;(#,##0)`, or `#,##0.00;(#,##0.00)` when the form shows cents. `(7,500)` becomes `-7500`. The partner sheets do the same. Text that is not clearly one amount stays as typed. EINs, SSNs, tax year and the other `_TEXT_FIELD_KEYS` always stay text.

**Text stays text:** Every row is written through `_append()`, so a value or filename starting with `=` is stored as text, never as a formula, and control characters are removed.

**Not-found fields:** Displayed as `"—"`.

### Sheet 2 — Summary

One row per partner. Columns: Partner Name, Partner EIN, Partnership Name, Tax Year, Warnings, Errors.

**Warning count:** `len(result.warnings)` — counts every warning on the result.

**Row fill:** Same green/amber/red logic as Analysis.

**Calibration note row:** When any result is uncalibrated, row 1 is a merged A1:F1 italic note starting `"Not calibrated: there is no calibration file for this tax year..."`. The header and data rows start at row 2.

**Note on `calibrated` detection in `build_workbook()`:**
```python
calibrated = not results or all(getattr(r, "calibrated", True) for r in results)
```
Shows the note when any result is uncalibrated.

### Sheets 3 to N — Per-Partner Drill-Down

One sheet per partner, named by `result.partner_name` (or filename fallback), truncated to 28 chars to leave room for dedup suffix (Excel's sheet name limit is 31 chars). Duplicate names get ` (1)`, ` (2)` suffixes. `_INVALID_SHEET_RE` strips characters Excel prohibits (`[\\/:?*\[\]]`).

**Layout:** Three columns: Field, Value, Confidence. Sections render as bold section-header rows (e.g., `── Income / Loss ──`). Each field in a section is one row. Confidence reads High, Low (check), Not found, Not calibrated, or Corrected by hand.

**Multi-code boxes:** Each code gets its own row labeled with the box's display name and code, e.g. `"  Box 20: Other Information Code Z"`.

**Amber highlighting:** confidence `"low"` and not corrected by hand → value cell gets `_AMBER` fill, for single values and for each code. Not-found fields show `"—"` with no fill.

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

**Fillable PDFs:** Values in ordinary form fields are read. If the fields are damaged or only exist as an XFA form, the app warns and asks for a flattened copy (print to PDF) instead.

**Temp files:** Each upload goes to its own `tempfile.mkdtemp()` directory. The previous batch's directories are removed on the next upload or Start Over, but the last batch stays in the OS temp folder after the app is closed.

**Item G checkboxes:** On the 2025 form the partner type is read from checkbox evidence. A PDF that prints the check as an image, or flattens it into something other than a widget, a drawn box, a check glyph or strokes inside the box, is reported as "could not be read reliably" rather than guessed.

**In-memory sessions:** All session data lives in the `_sessions` module dict. Restarting the server loses all in-progress work. The downloaded Excel is the only persistent artifact.

**Single-process concurrency:** The Flask development server is single-process. Two browser tabs sharing a session UUID will share state, which can produce race conditions. Multiple simultaneous users are not supported.

**Calibration coverage:** Coordinate bounds are vendor-agnostic (marked `"vendor": "generic"` in the output JSON). A label that appears at a different position in UltraTax vs. Drake may trigger false `low_confidence` warnings even when the value is correct. More calibration samples → more accurate bounds.

**Multi-code continuation pages:** The multi-code extractor uses `doctop` (document-level y-coordinate) to slice words below the "Other information" label. This works correctly for multi-page PDFs. If the Box 20 section wraps across multiple continuation pages, all codes should still be found.

**Whole-dollar amounts from 1 to 23** with no comma can't be told apart from box numbers, so they are not read as amounts.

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

### Packaging as a .exe

The Windows app is built with PyInstaller from `k1_extractor.spec`. PyInstaller is a **build-only** tool: it is not in `requirements.txt` and the app never imports it.

```
pip install -r requirements.txt pyinstaller
python -m PyInstaller k1_extractor.spec --clean
```

Output: `dist/K1Extractor.exe`, a single file with the console kept visible (closing it stops the local server). What the spec handles:
- `templates/` and `static/` are bundled as data; `app.py` finds them through `sys._MEIPASS` when frozen.
- pdfminer and pdfplumber package data and submodules are collected explicitly, since PyInstaller's import analysis misses them and extraction would otherwise fail only inside the exe.
- The Flask reloader is off (`use_reloader=False`), because it re-executes `sys.executable`, which doesn't work in a onefile bundle.

CI (`.github/workflows/ci.yml`) runs the test suite and builds the exe on `windows-latest` for every push to `main` and every pull request, then uploads it as the **K1Extractor-windows** artifact. CI downloads packages from PyPI to build; the app itself still makes no network calls. Calibration files are read from a `config/` folder in the directory the app is started from, and are never bundled into the exe.
