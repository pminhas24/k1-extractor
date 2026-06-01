# K-1 Extractor — Design Spec

**Date:** 2026-05-30
**Status:** Approved (v2 — addresses scale, calibration, multi-page, and workflow gaps)

## Problem

An accountant processes ~100 Schedule K-1 (Form 1065) PDFs per season, manually typing every field into Excel. This tool automates extraction into a structured, accountant-ready workbook with zero external API costs and no internet dependency.

## Constraints

- All processing must be local — no data leaves the machine
- No external API costs
- No internet dependency
- Must be usable by non-technical accountants
- Accuracy is the top priority over UX polish
- Phase 1: digitally generated PDFs only (Drake, UltraTax, ProConnect, etc.)
- Phase 2 (future): scanned/image PDFs via OCR

## Architecture

```
Browser (localhost:5000)
  Plain HTML/CSS/JS — upload, preview, inline edit, export
        │ HTTP
Flask App (Python)
  /upload   → receives PDF files
  /extract  → runs K-1 extractor per PDF
  /preview  → returns structured JSON
  /edit     → accepts inline field corrections from UI
  /export   → generates & streams Excel file
        │
K-1 Extractor (pdfplumber)
  Hybrid label + coordinate extraction
  Multi-page grouping + continuation schedule parser
        │
Excel Generator (openpyxl)
  Wide analysis sheet + per-partner drill-down sheets + warnings log
```

The Flask server runs on `localhost:5000` and auto-opens in the default browser on launch.

**Packaging note:** PyInstaller is the planned `.exe` packaging path but is non-trivial with Flask — static files, template paths, and pdfplumber's native dependencies all require special PyInstaller hooks. This is deferred to a dedicated packaging sprint, not bundled with v1 feature work.

## Stack

| Layer | Library | Reason |
|---|---|---|
| PDF parsing | pdfplumber | Best coordinate + text extraction for structured forms |
| Web backend | Flask | Lightweight, no overhead for a local-only tool |
| Frontend | Plain HTML/CSS/JS | No framework complexity; easy to maintain |
| Excel output | openpyxl | Full formatting control |
| Packaging (later) | PyInstaller | Single `.exe`, no Python install required |

## K-1 Extractor — Hybrid Approach

Extraction runs in four passes per PDF:

### Pass 1 — Document Fingerprinting
Scan the first page for vendor-specific strings to identify the generating software (Drake, UltraTax, ProConnect, etc.) and tax year. This determines which coordinate bounds config to load (see Calibration Strategy below).

### Pass 2 — Multi-Page Grouping
Before extracting any fields, group all pages in the PDF that belong to the same partner. This is non-trivial: a single K-1 package from a large partnership can span 2–6 pages including continuation schedules (Statement A, Box 20 supplemental statements, etc.).

Grouping strategy:
1. The first page of each K-1 always contains the partnership EIN and partner name in the header
2. Continuation pages are identified by the presence of a "Statement" or "Schedule" header, or by the absence of the standard K-1 header fields
3. Pages are associated to a partner by matching the EIN/partner name extracted from the most recent K-1 header page
4. If a continuation page has no matchable header, it is associated to the immediately preceding K-1

This produces a page group per partner: `[main_page, continuation_page_1, continuation_page_2, ...]`

### Pass 3 — Label-Driven Field Extraction
A master field map defines every IRS Box (1–20 + all supplemental items) by its official IRS label text. For each label:
1. pdfplumber locates the label across all pages in the partner's page group
2. A search region is defined (right of label or directly below, depending on the field)
3. The nearest value within that region is extracted

**Multi-value fields (e.g., Box 20):** Box 20 contains multiple codes (Z, AH, etc.) each with a separate value. These are extracted as a list of `{code, value}` pairs, not a single value. The Excel output renders each code on its own row within the Box 20 section.

**Continuation schedule fields (e.g., Statement A — UBIA of Qualified Property):** These appear on continuation pages with their own section headers. The extractor recognizes these headers and applies a separate field map for each known continuation schedule type.

### Pass 4 — Coordinate Validation
Each candidate value is checked against expected coordinate bounds for that field, loaded from the coordinate bounds config (see Calibration Strategy). Values outside expected bounds are flagged `low_confidence` rather than silently accepted.

For fields on continuation pages, coordinate validation is relaxed — these pages have less standardized layouts across vendors. Label-match confidence alone is sufficient for continuation page fields.

### Calibration Strategy for Coordinate Bounds

The coordinate bounds are **not hardcoded**. They are stored in a versioned JSON config file:

```
config/
  bounds_2023.json
  bounds_2024.json
  bounds_2025.json
```

Each file maps field names to expected coordinate ranges `{x_min, x_max, y_min, y_max}` for page 1 of a standard K-1 for that tax year. The document fingerprint (Pass 1) selects which file to load.

**Generating/updating bounds:** A `calibrate.py` utility accepts a folder of known-good K-1 PDFs (where every field has already been verified) and outputs a new bounds JSON by averaging the actual coordinates of each field across the sample set. This is run once per tax year when new PDFs become available, not during normal operation.

If no bounds file exists for a detected tax year, the extractor falls back to label-only extraction (Pass 3 only, Pass 4 skipped) and flags all fields as `low_confidence`.

### Extraction Result Schema (per PDF)

```json
{
  "partner_name": "John Smith",
  "partner_ein": "12-3456789",
  "partnership_name": "ABC Partners LLC",
  "partnership_ein": "98-7654321",
  "tax_year": "2024",
  "vendor": "drake",
  "pages": [1, 2, 3],
  "fields": {
    "box_1_ordinary_income": { "value": "45,230", "confidence": "high" },
    "box_2_rental_income":   { "value": "",       "confidence": "not_found" },
    "box_14_se_earnings":    { "value": "45,230", "confidence": "low" },
    "box_20": [
      { "code": "Z",  "value": "12,000", "confidence": "high" },
      { "code": "AH", "value": "3,500",  "confidence": "high" }
    ]
  }
}
```

Confidence levels: `high` | `low` | `not_found`

## Frontend UI — Four Screens

### Screen 1: Upload
- Large drag-and-drop zone with "Browse" fallback for multi-file select
- **Folder upload** uses `webkitdirectory` on the file input — works in Chrome and Edge (the required browsers for this tool). Firefox and Safari have known quirks; the UI displays a note: "Use Chrome or Edge for best results."
- "Process" button starts extraction

### Screen 2: Processing
- Progress list: each PDF filename with status (`extracting` → `done` / `warning` / `error`)
- Warnings shown for low-confidence fields
- Errors shown for unreadable PDFs (corrupt, password-protected, unrecognized layout)

### Screen 3: Preview, Filter & Inline Edit
- Table: one row per partner, all fields as columns (the wide analytical view)
- Field selector panel: checkboxes grouped by IRS section (Partner Info, Income/Loss, Deductions, Credits, etc.)
- Low-confidence values highlighted amber — clicking an amber cell opens an inline edit field so the accountant can correct the value before export, without leaving the app
- Not-found fields shown with a dash `—` and a dashed border — also clickable to enter a value
- Corrections are sent to `/edit` and held in server memory for the session — the exported Excel reflects all corrections

This inline edit capability means the accountant can complete their review and correction workflow entirely in the app before downloading. Once they download the Excel, it is the final corrected output.

### Screen 4: Export
- "Export to Excel" button — workbook downloads immediately
- Data already in memory (with any inline corrections applied); no additional processing delay

Navigation is linear (Upload → Processing → Preview → Export) with the ability to go back at any step.

## Excel Workbook Structure

The workbook has three types of sheets:

**Sheet 1 — Wide Analysis View**
One row per partner, one column per field — the primary analytical surface. This is what the accountant uses for cross-partner comparisons, sorting, and filtering. At 100 K-1s this is 100 rows × ~60 columns, which Excel handles without issue.

Columns: Partner Name, Partner EIN, Partnership Name, Tax Year, then all Box fields in IRS order, then all continuation schedule fields. Low-confidence values are amber. Not-found fields show `—`.

**Sheet 2 — Summary**
One row per partner. Columns: Partner Name, EIN, Partnership Name, Tax Year, Warning Count, Error Count.
Row color coding: green (clean), amber (warnings), red (errors). Lightweight overview for quick triage.

**Sheets 3–N — Individual K-1 Drill-Down**
One sheet per partner, named by partner name (truncated to Excel's 31-char limit). Layout mirrors IRS form sections as row groups. Intended for reviewing a single partner's K-1 in detail, not for analysis.

```
Section: Partner Information
  Partner Name        |  John Smith
  Partner EIN         |  12-3456789
  Partner Type        |  Individual

Section: Income / Loss
  Box 1  Ordinary business income (loss)  |  45,230
  Box 2  Net rental real estate income    |  —
  ...

Section: Box 20 — Other Information
  Code Z   QBI/QBID Information          |  12,000
  Code AH  Gross receipts                |  3,500
  ...
```

**Note on scale:** At 100 K-1s, the workbook has ~102 sheets. Excel can open this but may be slow on older machines. If performance is a reported issue, the mitigation is to make the per-partner drill-down sheets optional (toggled off by default at export time). The Wide Analysis View and Summary are always included.

**Warnings Log Sheet (last sheet)**
Lists every low-confidence and not-found field with source filename and page number — a single review checklist for the accountant.

## Error Handling

- PDFs that fail entirely (corrupt, password-protected, unrecognized layout) are skipped and reported — the batch never crashes
- Per-field extraction errors are non-fatal: field gets `not_found`, run continues
- All warnings and errors surface in the UI (Screen 2) and in the Excel warnings log sheet
- Page grouping failures (can't associate a continuation page to a partner) are reported as warnings on the affected PDF

## Field Coverage

All IRS Form 1065 Schedule K-1 fields:
- Partner identification (name, EIN, address, partner type)
- Partnership identification (entity name, partnership EIN, tax year)
- Boxes 1–20 (income/loss, deductions, credits, AMT items, foreign transactions, etc.)
- Box 20 multi-code fields (Z, AH, and all other codes) — each code extracted as a separate value
- Continuation schedules: Statement A (UBIA), and other known supplemental schedules

Field filter/selection in the Preview screen lets the accountant show only the columns they care about before export.

## Out of Scope (Phase 1)

- Scanned/image PDFs (OCR) — future phase
- Multi-user / hosted deployment — future option
- Saving sessions between runs — data lives in memory per session; the downloaded Excel is the persistent artifact
- PyInstaller packaging — deferred to its own sprint due to Flask/pdfplumber native dependency complexity
