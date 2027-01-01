# K-1 Extractor — Technical Architecture & How It Works

## 1. Project Overview

### Problem
An accountant processing 100 Schedule K-1 (Form 1065) PDFs per tax season must manually type every field value into Excel. This is slow, error-prone, and does not scale.

### What It Does
K-1 Extractor is a local-only Flask web app that:
1. Accepts batch uploads of K-1 PDFs through a browser UI
2. Extracts every IRS-defined field from each PDF using a 4-pass hybrid extraction engine
3. Lets the accountant review one K-1 at a time, with each warning beside its field, and correct values
4. Shows the PDF page beside the values, saves work to a file, and compares with last year's
5. Exports to Excel in one of three layouts, with a choice of visible fields, totals and a warnings list, and to CSV and printed review sheets

Everything runs on `127.0.0.1` (port 5000, or the next free port if 5000 is busy). No data leaves the machine. It ships two ways:

- **Windows app:** a single-file `K1Extractor.exe` built with PyInstaller from `k1_extractor.spec`. No Python or internet needed. CI builds it on every push and pull request (see Section 7, "Packaging as a .exe").
- **From source:** `pip install -r requirements.txt` once, then `python app.py`. No internet needed after that.

---

## 2. Full File/Folder Map

```
k1-extractor/
├── app.py                         Flask entry point: routes, session store, free-port pick, browser auto-open
├── form_labels.py                 What people see: form names, sections, plain-English warnings
├── client_files.py                Temp folder for uploads: deletes each PDF after reading, leftovers at startup
├── page_images.py                 Draws the PDF's pages for the Review screen; kept in memory, with a limit
├── checks.py                      Checks within a K-1 and between K-1s (warnings only)
├── saved_work.py                  The saved-work file: writes it, and checks all of it before opening
├── compare.py                     Matches this year's K-1s with last year's and lists the differences
├── version.py                     The version shown in the app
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
│   ├── page_grouper.py            Pass 2: tells K-1 form pages from attachments, one group per partner
│   ├── field_extractor.py         Pass 3: label-driven value extraction, multi-code pairs, Item G checkbox reader
│   ├── other_items.py             Items J, M and N, the Final and Amended boxes, and the tax year
│   ├── checkboxes.py              Collects checkbox evidence (widgets, drawn boxes, check marks) per page
│   ├── identity.py                Item B/E/F areas, SSN/EIN shapes, address detection
│   ├── form_fields.py             Reads values typed into a fillable PDF's text fields
│   ├── coordinate_validator.py    Pass 4: checks label coordinates against calibrated bounds, assigns confidence
│   └── orchestrator.py            Ties all 4 passes into extract_all_k1s(pdf_path) → [ExtractionResult, ...]
│
├── excel/
│   ├── __init__.py                Empty package marker
│   └── workbook_builder.py        The three layouts, field choices, hidden rows and ID removal
│
├── static/
│   ├── css/app.css                One accent color, system fonts, two-column Review on wide screens
│   ├── css/print.css, js/print.js The printed review sheets
│   └── js/app.js                  Upload, Review, Compare and Export
│
├── templates/
│   ├── index.html                 The three steps and the Compare screen; shown/hidden by JS
│   └── print.html                 The printed review sheets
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
│   ├── test_export_layouts.py     Three layouts, 1/5/100 K-1s, hidden rows, SSN/EIN removal, names
│   ├── xl.py                      Finds rows in a saved export by their form label
│   ├── test_form_labels.py        Form names and plain-English warnings; /edit details
│   ├── test_capital_recheck.py    Editing a capital amount checks the total again
│   ├── test_file_picker.py        Upload screen: list, duplicates, failures
│   ├── test_review_screen.py      Review screen: list, sections, warnings, saving, going back
│   ├── test_export_screen.py      Export screen: layouts, fields, counts, remembered choices
│   ├── test_click_away_edits.py   Review edits: only real changes are saved
│   ├── js_app.py, js/             Run the real page and app.js under Node, if Node is installed
│   ├── test_not_calibrated.py     "not_calibrated" in results; never shown to people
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
│   ├── test_page_view.py          Page pictures, positions, memory limit
│   ├── test_faster_review.py      Reviewed marks, undo, keyboard, search, sort
│   ├── test_more_items.py         Items J, M, N, Box 21, checkboxes, liability columns, tax year
│   ├── test_checks.py             Checks within and between K-1s
│   ├── test_saved_work.py         Saving, opening, and refusing changed files
│   ├── test_more_exports.py       Totals, CSV, print sheets, comparison
│   ├── test_other_forms.py        Forms 1120-S and 1041 are named, not read
│   ├── test_features_together.py  Features combined; nothing left behind or mixed up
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
- All words from the K-1's own form page are joined into a single string (not the first page of the PDF, which can be a cover letter with another date).
- `detect_vendor()` scans for vendor-specific signature strings: `"Drake Software"` / `"Drake Tax"`, `"UltraTax CS"`, `"ProConnect"`, `"Lacerte"`, `"GoSystem Tax RS"`. First match wins; falls back to `"generic"`.
- The tax year comes from `other_items.find_tax_year()`: the year in the form's title or after "calendar year". Any other date on the page is ignored. Two different years, or none, leave it blank with a `tax_year:` warning. It is the field `tax_year` and can be corrected (`result.tax_year` follows it).

**Output:** `vendor` string and `tax_year` string, both stored in `ExtractionResult`.

**Why it matters:** The tax year selects which `config/bounds_YYYY.json` is loaded in Pass 4. If the year is wrong (e.g., `"unknown"`), no calibration file matches and Pass 4 is skipped.

#### Pass 2 — Multi-Page Grouping (`extractor/page_grouper.py`)

**Purpose:** Tell the first page of each K-1 from everything that comes with it: attachments, statements, instructions, cover letters. All of those can say "Schedule K-1 (Form 1065)", so the title alone proves nothing.

**`page_kind()`** looks for what only the form prints:

| Result | Evidence |
|---|---|
| `FORM` | At least 5 lettered items (A, B, E, F, ...) and 8 numbered boxes; or the title, "Final K-1", items A, B, E and F and a box, with no attachment word ("Statement", "STMT", ...) in the heading |
| `UNCLEAR` | Some of that, but not enough: 3 lettered items, or the title with 2 items or 5 box labels |
| `OTHER` | Anything else |

**`group_pages()`** puts every page in exactly one `PageGroup`:
- Only a `FORM` page starts a partner. Pages after it belong to that partner; pages before the first one go to the first partner.
- An `UNCLEAR` page never starts a partner. A warning names the page.
- With no `FORM` page at all there is one group. Nothing is read, and the warning names the `UNCLEAR` page that comes closest, if any.

**Values come from the form page only.** Attachments repeat the form's labels with other amounts, and Box 20's section has no box after it to stop at. The other pages are named in a `pages:` warning, so no page disappears without a word.

**Multi-partner PDFs are supported.** The orchestrator extracts every group, and each partner's fields are read only from that partner's own pages (no cross-partner label bleed). In the app, a single-partner file keeps its upload id as the result key; a multi-partner file gets `fid:1`, `fid:2`, … so each row can be edited on its own, and `/status` shows the worst status among that file's partners (error > warning > done).

#### Pass 3 — Label-Driven Field Extraction (`extractor/field_extractor.py`)

Pass 3 is the core extraction logic. It processes the words of the K-1's own form page.

**`find_label_position(words, label)`**

Converts both the target label and the word list to lowercase, normalizes Unicode apostrophes/quotes to ASCII (IRS PDFs use curly quotes in labels like "Partner's"), then performs a sliding-window token match: if `label` is N tokens, it looks for any consecutive N words in the page that match exactly. Returns a bounding box dict `{x0, top, x1, bottom, doctop}` for the matched span, or `None` if not found.

**Amount fields — `place_amounts()` with column limits**

On the 2025 IRS form each amount is printed in a field box just **below** its label (about 11 pt lower), and Part III has two columns side by side. Every amount word is given to exactly one label:

1. **Column:** only labels whose column holds the word count. A label's column runs from its left edge to the next column start on its right: the left edge of a `box_*` label, or the box number printed just left of one (the "14" before "Self-employment earnings (loss)"). Nothing else starts a column: not other labels, and not stray numbers such as an Item J `20 %`, so the capital account and liabilities keep their full width. `column_right_limits()` computes this.
2. **Owner:** the label on the same line to the word's left (centres within 4 pt), or else the nearest label above it whose centre is 4–20 pt higher.
3. **Never guess:** a box that gets one amount takes it; a box that gets two different amounts is left blank with confidence `low` and a warning listing both. Item K1 has a Beginning and an Ending column, each its own field (`liability_*_beginning` and `liability_*`). `beginning_ending_split()` finds where one column ends; an amount across that line belongs to neither, and both are left blank with a warning. Amount words that fit no label are left unplaced.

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

**Checkboxes: Item G, Item M, Final and Amended K-1**

For every checkbox, only ink that clearly is a tick counts as one: a check glyph, an X, a dark-filled box, or a stroke in the middle of the box and not much larger. Any other character, dark shape, picture, note or crossing line on a box makes it *unclear*: the value is blank with a warning, never "No". A background that covers more than half the page is ignored.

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

A filled field never just disappears: a field or page of fields that can't be read, and a typed dollar amount outside every box the app reads (such as a field the form doesn't have), each give a `form_fields:` warning.

#### Pass 4 — Coordinate Validation (`extractor/coordinate_validator.py`)

**Purpose:** Confirm that the label found in Pass 3 is actually in the expected position on the page. Catches cases where a generic label text (e.g., `"Royalties"`) is found in a page footer or supplemental section rather than the actual Box 7 location.

**How it works:**

`validate_coordinate(field_key, x, y, page, bounds)` checks whether the label's `x0` and `top` values fall within the stored `{x_min, x_max, y_min, y_max}` for that field on that page number. Returns `"high"` if inside bounds, `"low"` otherwise.

`load_bounds(tax_year, config_dir)` reads `config/bounds_{tax_year}.json`. Returns `None` if the file does not exist.

**No-calibration fallback:** When `bounds is None`, nothing has been position-checked. Found values are labelled `confidence = "not_calibrated"` (not `"high"`), `not_found` and `low` stay as they are, and `calibrated = False` is set on the `ExtractionResult` and kept through `/preview`. No `low_confidence` warnings are emitted. People never see this label: the app and every export ask them to check the values, whatever the tax year.

**Warning semantics (as of the current codebase):**
- `not_found` fields → stored in `FieldValue.confidence`; only the identity fields (partnership/partner name and EIN, partner type, entity type) also add `"not_found: {field_key} (expected on every K-1)"`
- `low_confidence` fields → added as `"low_confidence: {field_key}"` to `warnings` list (only when bounds exist and value was extracted)
- Item G that can't be decided → `"partner_type: Item G ..."` with a plain-language instruction
- A box with more than one amount → `"{field_key}: found more than one amount ..."`
- A multi-code amount with no code letter → `"{field_key}: found 31,950 with no code letter ..."`
- Typed text that isn't an amount → `"{field_key}: found "SEE STMT", which is not one clear amount ..."`
- Form fields that can't be read, or typed amounts no box claims → `"form_fields: ..."`

Correcting a field by hand (`/edit`) removes that field's own warnings. Editing a `capital_*` field also reruns the orchestrator's `_capital_total_warning()`, so the `capital_account:` warning is removed, updated or added.

`form_labels.review_notes(warnings, fields)` turns these strings into `{field, group, message}` notes in plain English. The Review screen shows each note beside its field, and the Warnings sheet lists them. A value still marked `low` with no warning of its own gets a general one. Field keys such as `box_14` never reach a person.

### How `field_map.py` Works

Each entry in `FIELD_MAP` is a dict with these keys:

| Key | Type | Purpose |
|---|---|---|
| `label` | str | Exact IRS form label text used for `find_label_position()` token matching |
| `display_name` | str | Readable name. The screens and Excel use `form_labels.py` instead |
| `section` | str | IRS section grouping (must be in `SECTIONS_ORDER`) |
| `search_direction` | str | `"right"` or `"below"` — which search function to call |
| `multi_code` | bool | Optional; `True` for boxes 11, 13, 14, 15, 17, 18, 19, 20 |
| `reader` | str | Optional; the field is read by its own function in `other_items.py`, not by the label search |
| `name` | str | Optional; the shown name where the label alone isn't clear ("Recourse, ending") |
| `legacy_labels` | list | Optional; older label texts tried when `label` isn't found (e.g. Item H for partner type) |

`BOX_20_CODES` maps letter codes (`"Z"`, `"AH"`, etc.) to their IRS description strings. Not currently used in extraction logic — it's a reference dictionary for potential future use in the Warnings sheet or UI tooltips.

`SECTIONS_ORDER` is no longer used for display. `form_labels.GROUPS` sets the sections and their order on the screens and in Excel.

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

All routes are in `app.py`. Session state is stored in the module-level `_sessions` dict, keyed by a UUID stored in the Flask session cookie. Each session holds `uploads`, `results`, `corrections`, `status`, `pages` (page sizes) and `last_year` (the file open in Compare). The page pictures are in `page_images.PageImages`, by session.

| Route | Method | Input | Output |
|---|---|---|---|
| `GET /` | — | — | Renders `templates/index.html` |
| `POST /reset` | — | — | Clears everything of the session, with its page pictures and last year's file; returns `{"ok": true}` |
| `POST /upload` | multipart/form-data `files` | One or more PDF files | `{"file_ids": [...]}` — each file gets a UUID; saved to its own folder (`client_files.new_folder()`) and deleted when its extraction ends |
| `POST /extract` | JSON `{"file_ids": [...]}` | List of file IDs from /upload | `{"ok": true}` immediately; extraction runs in a background `threading.Thread` |
| `GET /status` | — | — | `{file_id: status_string, ...}` where status is one of `"pending"`, `"extracting"`, `"done"`, `"warning"`, `"error"` |
| `GET /preview` | — | — | JSON array of all extraction result dicts (serialized `ExtractionResult` objects), each with its `file_id`, `warnings` and `calibrated`, plus `notes` and `problems`: the warnings and errors in plain English |
| `POST /edit` | JSON `{"file_id", "field_key", "value", ["code"], ["occurrence"]}` | — | Updates the field in session and sets `corrected: true`. Multi-code fields need `code` (400 without it; an unknown code is added; `occurrence` picks one of several equal codes). Names and ID numbers are updated on the result too. Unknown `file_id` or `field_key` → 404. The blank placeholder `—` is refused (400). The page only posts a value that really changed Refused with 400: a code that is blank or over 10 characters, text that can't be saved, and a tax year that isn't four digits |
| `GET /export` | `?layout=sheet\|tabs\|files&show=filled\|all\|choose&fields=box_1,...` | — | Streams `k1_export.xlsx`, or `k1_export.zip` for `files`. Defaults: `sheet`, `filled`. An unknown choice → 400 |
| `GET /export/counts` | Same as `/export` | — | `{shown, hidden, left_out, kept}`: field counts, ID numbers left out, unticked fields that stay visible because of a warning |
| `POST /undo` | JSON `{"file_id"}` | — | Takes back the K-1's last correction, with its warnings |
| `POST /reviewed` | JSON `{"file_id", "reviewed"}` | — | Sets or clears the mark. Any edit clears it |
| `GET /page/<file_id>/<n>` | — | — | The picture of page n, only for the K-1 it belongs to |
| `GET /save`, `POST /open` | Saved-work file as the plain body | — | Saves everything, or replaces everything. A bad file → 400 and no change |
| `GET`, `POST`, `DELETE /compare` | Saved-work file as the plain body | — | The comparison; opens or closes last year's file |
| `GET /export/csv`, `GET /print` | Same as `/export` | — | The CSV; the printed review sheets |

**Session state flow:**
1. `/upload` → writes to `data["uploads"]`, sets `data["status"][fid] = "pending"`
2. `/extract` → background thread updates `data["status"]` to `"extracting"`, then writes to `data["results"]` and sets final status
3. `/status` → frontend polls this twice a second until all statuses are non-pending/extracting
4. `/preview` → returns `data["results"].values()`
5. `/edit` → mutates in-memory result dict (corrected values flow into export)
6. `/export` → reads `data["results"]`, calls `_dict_to_result()` to reconstruct objects, builds workbook

**Serialization:** `_result_to_dict()` converts `ExtractionResult` to a plain JSON-serializable dict. `_dict_to_result()` reconstructs it in reverse. List fields (Box 20 multi-code) are serialized as `[{code, value, confidence, corrected}]`.

**Secret key:** `app.secret_key = os.environ.get("FLASK_SECRET", os.urandom(24))` — random per process start; sessions are invalidated on server restart.

---

## 5. Excel Output

Built in `excel/workbook_builder.py` with openpyxl.

| Function | Result |
|---|---|
| `build_workbook(results, layout, choice, names)` | One workbook: `"sheet"` (tab "K-1s") or `"tabs"` ("Overview" and a tab per K-1). Both end with "Warnings" |
| `build_zip(results, choice, names)` | One workbook per PDF, and `Summary.xlsx` with the totals and the comparison. A PDF with several K-1s also gets an Overview |
| `build_csv(results, choice, names)` | One row per K-1, from the same plan. Only the fields that show. UTF-8 with a BOM |
| `review_sheets(...)` | What `templates/print.html` prints |
| `field_counts(results, layout, choice)` | The counts for the Export screen |

`names` maps each `source_file` (a temporary path) to the file name the user knows.

**One plan for everything:** `_plan(k1s, choice)` works out the rows for K-1s shown side by side: one K-1 on its own tab, up to four (`K1S_ACROSS`) in a block of the one-sheet layout. Writing and counting both use it, so the numbers on the screen match the file.

**Field choices** (`Choice`): `filled` hides a row that is empty for every K-1 in its block, `all` hides nothing, and `choose` hides the fields that aren't picked. A ticked field shows even when it is empty. A field with a warning is never hidden. A capital account total warning keeps all six capital rows visible.

**Hidden rows** have `hidden` and `outlineLevel = 1`, and the row after each group has `collapsed`. `sheet_format.outlineLevelRow = 1` makes Excel draw the 1 and 2 buttons. A section heading is hidden with its last field and counts in the note at the top.

**Left-out ID numbers:** with `choose`, an unticked `partner_ein` or `partnership_ein` gets no row or column, not even a hidden one. `_Redactor` also replaces those numbers, and anything shaped like an SSN or EIN, in all other text in the file. For a masked number (`XXX-XX-1234`) only the whole masked text is replaced, so an amount of 1,234 is never touched. Their warnings stay, without the number.

**Values:** `_amount()` turns text that is clearly one amount into a number with the format `#,##0;(#,##0)`, with cents when printed. `capital_withdrawals` is always written negative. Each letter code has its own row. `form_labels.TEXT_FIELDS` stay text. All text goes through `_Sheet.write()`, which stores `=...` as text and removes control characters.

**Status:** "Read from PDF", "Check" (amber) or "Corrected by hand". An empty, unflagged field has none.

**Totals** (more than one readable K-1): `_total_rows()` adds only values that are an amount and not `low`, and counts the K-1s left out as blank or unclear. Partnerships are told apart by EIN, or by name when the EIN is masked or missing.

**Compare** (while last year's file is open): written from `compare.compare()`. Last year's ID numbers go through the same `_Redactor`.

**CSV text** that starts with `=`, `+`, `-`, `@`, a tab or a line break, and isn't an amount, gets a `'` in front.

**Names:** tab and file names are unique ignoring case, and never hold anything shaped like an SSN or EIN.

**Printing:** every sheet is fitted to one page wide. Overview and Warnings are landscape. Each block of the one-sheet layout starts a new page.

**Freezing:** labels and headers stay in view. With more than one block, the one-sheet layout freezes only the title and labels, because the partner names change on the way down.

---

## 6. Known Limitations

**PDF type:** Works only on PDFs with real text. `extractor/scans.py` looks at each page's words and pictures and calls it text, a scan, a scan with recognised (OCR) text (invisible, or painted over by a large picture), ordinary text on a picture, or blank. A PDF with nothing to read returns one empty K-1 with the `scan:` warning "This looks like a scan. Enter it by hand.", which stays after edits. Scanned pages among others are named in a warning, blank pages are not. OCR text is read, with a warning to check every value.

**Fillable PDFs:** Values in ordinary form fields are read. If the fields are damaged or only exist as an XFA form, the app warns and asks for a flattened copy (print to PDF) instead.

**Temp files:** `client_files.py` keeps each upload in this run's own temp folder, deletes it when its extraction ends, and clears folders of earlier runs at startup. See SECURITY.md, section 5. A PDF is read once; a second `/extract` for the same id does nothing.

**Item G checkboxes:** On the 2025 form the partner type is read from checkbox evidence. A PDF that prints the check as an image, or flattens it into something the app doesn't recognise as a tick, is reported as "could not be read reliably" rather than guessed.

**In-memory sessions:** All session data lives in the `_sessions` module dict. Restarting the server loses all in-progress work. Only downloads persist: Excel, CSV and the saved-work file.

**Single-process concurrency:** The Flask development server is single-process. Two browser tabs sharing a session UUID will share state, which can produce race conditions. Multiple simultaneous users are not supported.

**Calibration coverage:** Coordinate bounds are vendor-agnostic (marked `"vendor": "generic"` in the output JSON). A label that appears at a different position in UltraTax vs. Drake may trigger false `low_confidence` warnings even when the value is correct. More calibration samples → more accurate bounds.

**Attachments are not read.** Amounts that are only on a statement or continuation page (Box 20 details, for example) are not in the export. A warning names those pages.

**Whole-dollar amounts from 1 to 23** look like box numbers. They are read when their place makes it clear, and otherwise left blank with a warning.

**Numbers that fit no box** are never dropped silently. Every number in Part III and Items K to N is read into a box or named in a warning with its page and place (`stray_numbers` in `field_extractor.py`). A number in an unusual shape, such as `1,234-` or `<1,234>`, and a statement reference, such as `See Stmt 24`, leave the box blank with a warning. In a box with letter codes, one code without an amount or one amount without a code leaves the whole box blank with a warning, because the amounts may be printed a line off.

**Other K-1 forms:** `page_grouper.other_form()` knows Forms 1120-S and 1041 by the title in the page's heading. They are never read: a PDF with only such a form gives an error result with its `form`, and such a page among 1065 K-1s is named in a warning. To support one, add its blank IRS form to `tests/pdfs/` and build a field map from it.

**Speed and memory:** 100 one-page K-1s take about 35 seconds on a 2026 laptop, mostly in pdfplumber. The app uses about 200 MB at its highest.

---

## 7. How to Extend

### Adding a New Field

1. Add a new entry to `FIELD_MAP` in `extractor/field_map.py`:
   - `label`: must be the exact label text from the IRS PDF (check with pdfplumber's debug output or `pdf.pages[0].extract_words()`)
   - `display_name`: what you want shown in Excel column headers
   - `section`: must be an existing value in `SECTIONS_ORDER`, or add a new section to that list
   - `search_direction`: `"right"` for most fields; `"below"` for multi-line text blocks
2. If the field has sub-codes (like Box 20), set `"multi_code": True` and add handling in the orchestrator's `_extract_fields()` loop.
   A new field changes what a saved-work file must hold: raise `FORMAT` in `saved_work.py` and decide how older files are opened.
3. Fields named `box_*`, `capital_*`, `liability_*` or `item_j_*` are placed by `form_labels.py`. Add any other field to `_ITEMS` and `GROUPS` there.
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
