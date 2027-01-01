# STATE — K-1 Extractor Autonomous Loop

Read this file at the START of every loop run. Update it at the END of every run
(and after any verifier verdict). Keep it short and factual — this is working memory,
not a journal. Date every entry `YYYY-MM-DD`. Never delete Lessons.

## Current status

- **Released:** v1.0 (2026-12-25), tag `v1.0` at e4599c5. The older goal items (a)-(e) are all done and verifier-PASSED.
- **Active work:** version 1.1 on branch `feat/v1.1` (from main f75e9f4), plan pasted by Parneet: one run, two
  passes. Not pushed. Parneet pushes, merges, tags and releases.
- **Pass 1 (build):** all 8 features committed. Features 3 and 4 were reduced in pass 2 (see below).
  Feature 8 is reduced: the blank Forms 1120-S and 1041 K-1 are
  missing from `tests/pdfs/`, so those forms are only named, never read.
- **Pass 2 (fix everything):** list below done. Verifier round 1 (e801f38): FAIL, six findings. Round 2 (4faaf20): FAIL, two of them only partly fixed, and outdated docs. Round 3 (1b119c0): FAIL on checkboxes a third time, so the Final K-1, Amended K-1
  and Item M readers were taken out (plan, pass 2 step 7). Item G reads its boxes with the v1.0 code again.
  Round 4 (99414c7): **PASS**. Next: Parneet reviews and pushes.
- **Full `pytest` suite:** 1516 tests (2026-12-31), 1296 before v1.1. Run it from a folder
  outside the repo if `config/bounds_2024.json` exists locally (see Facts).

## Pass 2 list (version 1.1)

- [x] Every screen in a real browser (synthetic K-1s).
- [x] Batch of 100 K-1s: read in 33.8 s, 205 MB peak, page pictures 9 MB.
- [x] Attack: wrong values, ID leaks, data on disk, tampered files, mixing up K-1s, features together
  (`tests/test_features_together.py`, shifted prints in `tests/test_more_items.py`).
- [x] Exe: bundles pypdfium2 and Pillow; the local build passed the smoke test, which now draws a page.
- [x] Docs, version 1.1.0, release notes.

## Facts learned

- 2026-07-17: Successful extractions store the full temp path in `source_file`
  (`app.py` /extract stores `extract_k1(upload_info["path"])` output verbatim), while
  the error fallback stores just the upload `name` — so filename-based matching in the
  frontend could never work for successful files. Root cause of item (a).
- 2026-07-17: Route tests seed session state by setting `sess["id"] = "test-session"`
  via `client.session_transaction()` and writing directly into `app._sessions` — the
  `client` fixture in `tests/test_routes.py` clears `"test-session"` between tests.
- 2026-07-17: `/preview` now returns `file_id` on every result
  (`{**result, "file_id": fid}`); frontend edit handler uses `result.file_id` directly.
  Any future serialization change must preserve this key.
- 2026-07-17: Item (b) — the server's with-code list branch in `/edit` always worked;
  the real bugs were (1) the frontend never sent `code` and (2) three silent-no-op
  200 paths (code-less list edit, unknown code, unknown file_id/field_key). `/edit`
  contract now: 404 unknown file/field, 400 code-less list edit, unknown code is
  APPENDED as corrected (the "supported" branch of GOAL's supported-or-rejected rule).
- 2026-07-17: Fixture-PDF layout rules that make the extractor work (tests/pdfs/
  generate_fixtures.py): "right" values go on the SAME baseline right of the label
  (find_value_right Pass 2 — Pass 1 needs a 0.5-10pt y-offset and is skipped for
  same-line); "below" values must sit within the label's horizontal span ±15pt;
  rows ≥20pt apart prevent cross-box bleed; every amount must be unique per partner
  or the orchestrator dedup pass clears the lower field. Raw PDF 1.4 + uncompressed
  streams + base-14 Helvetica is enough for pdfplumber; generator is byte-for-byte
  deterministic.
- 2026-07-17: Fixture PDFs are text-classified by git (uncompressed streams, no NUL
  bytes) — .gitattributes `*.pdf binary` prevents CRLF corruption on checkout. When
  extending the generator, only ADD specs; never touch k1_page/build_pdf code paths,
  so committed fixtures stay byte-identical (hard constraint 5). Verify with
  `git hash-object --no-filters <pdf>` == `git rev-parse HEAD:<pdf>`.
- 2026-07-17: Multi-partner results are keyed "fid:1", "fid:2"… in app._sessions
  (single-partner keeps plain fid); /status stays keyed by upload fid with
  worst-of-partners status (error > warning > done).
- 2026-07-17: Frontend multi-code cells are edited as free text "CODE=value; CODE=value";
  the blur handler parses pairs, uppercases codes, sends one /edit per pair, and always
  re-renders from a fresh /preview so the table can never show state the server rejected.
  Item (e) should reuse this path unchanged — it is not box_20-specific.
- 2026-07-20: `/edit`, `/preview` serialization (`app.py` `_result_to_dict`/`_dict_to_result`),
  and Excel Analysis/Summary sheets (`workbook_builder.py` `_field_display`/`_field_confidence`)
  were ALREADY generic on `isinstance(fv, list)` since item (b)/(c) — only two places were
  still box_20-only: `orchestrator.py`'s extraction branch (`field_key == "box_20"`) and
  `workbook_builder.py`'s `_build_partner_sheet` label formatting. Both generalized for (e).
- 2026-07-20: Multi-code section bounding: to stop one box's codes bleeding into the next
  (e.g. box_14 followed immediately by box_15 on the page), `_extract_fields` now does a
  first pass locating ALL fields' label positions before extracting any values, then bounds
  each multi-code section to `(this_label_doctop, next_label_doctop_found_anywhere)`. Renamed
  `extract_box_20_codes` → `extract_multi_code_pairs` in `field_extractor.py` (function body
  was already generic; only the name and the orchestrator's `if field_key == "box_20"` gate
  were box_20-specific).
- 2026-07-20: `generate_fixtures.py`'s `k1_page()` multi-code loop was hardcoded to only
  place box_14/box_20 sections; generalized to a `multi_code_rows` list covering all 8
  multi_code boxes (11/13/14/15/17/18/19/20), driven by literal label strings copied from
  `field_map.py` (not imported, to keep the generator runnable via `python
  tests/pdfs/generate_fixtures.py` without sys.path tricks). Verified byte-identical
  regeneration of all pre-existing fixtures via `git hash-object` before/after. New fixture
  `multi_code_boxes.pdf` (box_14 + box_18 adjacent, proves no cross-box leak end-to-end).

- 2026-07-20: Root cause of the "0 treated as absent" bug: `field_extractor.py`'s
  `_BOX_NUM_RE` (`^\d{1,2}[a-c]?$`) exists to filter out box-number labels ("14", "9a")
  bleeding through as values, but it also matched the bare string "0" — so any field
  whose real value is 0 (e.g. `capital_other`, or any "right"-direction numeric field)
  got silently filtered out of both passes of `find_value_right` and came back as
  `not_found`. Fix: IRS K-1 box numbers only run 1-20 and are never 0, so the regex was
  tightened to `^(?:[1-9]|1[0-9]|20)[a-c]?$` — "0" no longer collides with box-number
  filtering. This was NOT a `if value:`-style truthy bug (raw extracted values are
  always non-empty strings like `"0"`, which is truthy) — it was a regex over-match
  with the same practical effect.
- 2026-07-20: Second-order form of the same bug class: `orchestrator.py`'s
  bleed-through dedup pass (`_extract_fields`, ~line 108) clears a field to not_found
  when it has the SAME value as the adjacent field, on the theory that repeated
  non-blank amounts are usually one value bleeding into two boxes. But "0" is an
  extremely common LEGITIMATE value across many unrelated boxes on a real K-1 (most
  boxes are usually 0) — so before the fix, two genuinely-zero adjacent boxes would
  trigger a false-positive dedup and one would wrongly be cleared. Fixed by excluding
  `fv1.value == "0"` from the dedup trigger condition.
- 2026-07-20: `excel/workbook_builder.py`'s `field_val.value if field_val.value else
  "—"` and `static/js/app.js`'s `fv.value || '—'` were checked and are SAFE despite
  being truthy checks — extracted values are always strings, and the string `"0"` is
  truthy in both Python and JS, so these don't need `is not None`/`!== null` guards.
  Only fix a truthy check here if a value is ever stored as an actual int/float 0
  instead of the string `"0"`.

- 2026-12-21: Part III on the real 2025 form: amounts sit in field boxes ~11pt BELOW
  their labels, in two columns. Amount fields now use `field_extractor.place_amounts`:
  each amount word goes to one label (same line to its left, else nearest label above
  within 20pt) inside its column (`column_right_limits`: next label or box-number token
  to the right). Two amounts for one box -> blank, "low", warning. The adjacent-box
  dedup pass was removed (one owner per word makes it unnecessary, and it dropped real
  equal amounts such as Box 1 = Box 14). Multi-code sections are column-bounded and warn
  on amounts with no code. `find_field_label` prefers a label printed after its box
  number ("Credits" also appears in the Part III title). /edit clears the corrected
  field's own warnings. The fixture rule above about amounts needing to be unique per
  partner no longer applies.
- 2026-12-21: `tests/pdfs/k1_2025_demo.pdf` is an incremental update on top of the IRS
  form in test_k1_partner3.pdf (that file is read, never changed), built by
  `generate_fixtures.build_flattened_2025_form`: form content kept, old overlay, fields
  and AcroForm dropped, values printed in the form's own field boxes. Tests also build
  tmp PDFs with the same function for other value sets.
- 2026-12-21: Only `box_*` labels and the box number just left of each start a column
  (`column_right_limits`). Item K1 has Beginning and Ending columns; a Beginning amount
  leaves the liability blank with a warning.
- 2026-12-21: `extractor/form_fields.py` turns typed form-field values into words with
  `form_field`/`form_line`/`form_rect` keys. They are never labels or box numbers, and
  their column goes by the middle of the field box. Test PDFs come from
  `generate_fixtures.build_fillable_2025_form`.
- 2026-12-21: Excel amounts are numeric cells, so tests compare with `45230`, not
  `"45,230"`. All rows go through `_append`, which keeps `=...` as text.
- 2026-12-21: A local, git-ignored `config/bounds_2024.json` makes 6 e2e tests fail
  (`calibrated is False`) when pytest runs from the repo root. CI has no such file.
- 2026-12-21: `tests/js_app.py` runs the real `app.js` under Node when Node is
  installed; otherwise those tests skip.
- 2026-12-24: The 2026-12-21 gaps are fixed on `build`: statement references ("See Stmt 24", with
  its number far away or on the next line) are never amounts, and a cleared code shows green only
  when the server saved it (a new code without an amount gets a 400). Known gap, not fixed: on the
  older layout with no item H or I, a blank partner name can return a label with unusual text
  after it, such as `Distributions (see instructions)`.
- 2026-12-21: `extractor/identity.py` holds the rules for items B, E and F. A bare 1-23
  is an amount unless its own box label follows it; doubtful ones are left blank with a
  warning (`doubtful_small_numbers`).

- 2026-12-22: Capital account and liability rows (`capital_*`, `liability_*`) never use
  the "below" rule. `place_amounts` gives them only amounts on their own line: from 8pt
  above to 4pt below the middle of the label's LAST line ("Qualified nonrecourse
  financing" takes two). On the 2025 form that matches the field box between the row
  rules. An amount within 20pt of a row but on no row's line, or on two at once, is
  "unclear": the nearest row is left blank with a warning (beside the row's own clear
  amount, a doubtful small number there is dropped). Tested at every 1pt shift from
  4pt up to 4pt down (`tests/test_row_shift.py`).
- 2026-12-22: When all six capital amounts are read and beginning + contributions +
  net income + other - withdrawals != ending, a `capital_account:` warning shows both
  totals. Withdrawals count as positive whether printed 7,500 or (7,500). Values are
  never changed.

- 2026-12-22: `form_labels.py` is the only place that turns field keys and extractor
  warnings into words for people. `/preview` adds `notes` ({field, group, message}) and
  `problems`; raw `warnings` and `errors` stay as they were.
- 2026-12-22: The Review screen redraws after each save. `renderDetail` keeps text being
  typed, focus and scroll, but only for the same K-1, and waits for the mouse button to be
  released. `tests/js/fake_page.js` runs the real template and `app.js` under Node.
- 2026-12-22: Editing a `capital_*` field reruns the orchestrator's
  `_capital_total_warning`. A PDF with no readable text comes back as an empty K-1, not an
  error; `review_notes` explains it.
- 2026-12-22: `excel/workbook_builder.py`: `_plan` decides rows and hidden rows for both
  the file and the counts on the Export screen. Text goes through `_Sheet.write`, which also
  removes ID numbers that were unticked. Excel shows the 1/2 outline buttons only when
  `sheet_format.outlineLevelRow` is set.
- 2026-12-22: Item E is still listed after Item F; only A before B was asked for.

- 2026-12-24 (v1.0, branch `build`): `client_files.py` owns every uploaded PDF. One folder per
  run with a locked marker file; the OS drops the lock however the app ends, so the next start
  can tell a leftover from a second running copy. `app.py` deletes each PDF in the `finally` of
  its extraction, before its status changes. `_refuse_other_sites` checks Host and Origin
  against the server's own `SERVER_PORT`. The guard hook also blocks foreign URLs in tests, so
  those use other ports, `null` and look-alike hosts.

- 2026-12-24: `page_grouper.page_kind` decides FORM / UNCLEAR / OTHER from lettered items and
  numbered boxes; the title proves nothing. Values are read from the form page only. Attachment,
  leading and unclear pages are named in `pages:` warnings. Tests that use bare labels start
  with `tests.conftest.form_top()`, or the page counts as "not a K-1" and nothing is read.

- 2026-12-24: No silent blanks. `place_amounts` places every number-like word
  (`is_number_word`), and one that isn't clearly an amount ("1,234-", "(1,234") leaves its box blank
  with a warning. What is left over in Part III and Items K to N goes to `stray_numbers`: it flags
  the box above within 60pt, or gives an `unplaced:` warning (Box 21, Item N, unknown boxes).
  `form_text_ids` holds the form's own sentences about statements; any new rule about the word
  "statement" must exclude them.
- 2026-12-24: Without a clear form page nothing is read at all, not even from the closest page.

- 2026-12-24: `extractor/scans.py` calls each page text, scan, recognised (OCR) or blank. A `scan:`
  warning is never cleared by an edit, on purpose. `version.py` holds the version; release notes are
  in `docs/RELEASE_NOTES_v1.0.md`. Fake scans for tests: `tests/fake_scans.py`.
- 2026-12-24: In a multi-code box, one code without an amount or one amount without a code means the
  amounts may be printed a line off, so none of that box's pairs are used and all are named in a
  warning. OCR text on a scan is told by invisible or painted-over text, not by the picture alone.
- 2026-12-24: v1.0 work is on `build` in four groups, each with verifier PASS: client files (2a7e1d4),
  attachment pages (8aa9a7c), no silent blanks (1867b95), scans and release prep (6e2620c). 1296 tests.

- **Partner type (updated 2026-12-21):** on the 2025 form the general/limited partner
  question is Item G, answered with checkboxes. `partner_type` now reads it with
  `field_extractor.read_item_g` from checkbox evidence collected by
  `extractor/checkboxes.py` (widgets, drawn boxes, X/check glyphs). Neither, both or
  unreadable boxes give an empty value with confidence "low" plus a `partner_type:`
  warning, never a guess. The old "H General partner or LLC" text label is kept as
  `legacy_labels` for the older free-text layout. Item I1 is the separate
  `entity_type` field.
- 2026-12-31 (v1.1): Items J and N and the tax year have their own readers in
  `extractor/other_items.py` (`reader` in `field_map.py`). A new field also changes the saved-work file: see `saved_work.FORMAT`.
- 2026-12-31 (v1.1): `checks.py` works out its warnings at `/preview` and export, they are never stored.
  `compare.py` matches by full ID numbers only.
- 2026-12-31 (v1.1): known and accepted: a number printed over the form's own label text in Item J
  can go unnamed; a liability amount on the rule between two rows goes to the nearer row.

## Lessons

- 2026-07-17: Previous run was interrupted (out of credits) mid-item with the fix +
  test already written but unverified AND an out-of-scope `.gitignore` edit that
  deleted the `!tests/pdfs/*.pdf` exception item (d) requires → on resume, always
  `git diff` first and revert anything not belonging to the active item before
  verifying (the .gitignore change was reverted 2026-07-17).
- 2026-07-17: Fix existed before its test was seen failing → verified RED honestly by
  `git stash push -- app.py static/js/app.js`, running the new test (failed at the
  `file_id` assertion), then `git stash pop`. Do this whenever code precedes test.
