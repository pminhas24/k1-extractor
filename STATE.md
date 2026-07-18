# STATE — K-1 Extractor Autonomous Loop

Read this file at the START of every loop run. Update it at the END of every run
(and after any verifier verdict). Keep it short and factual — this is working memory,
not a journal. Date every entry `YYYY-MM-DD`. Never delete Lessons.

## Current status

- **Active item:** PAUSED 2026-07-17 (user out of credits) — next up: (e) multi-code
  extraction for boxes 11/13/14/15/17/18/19. Item (e) NOT started: no code, no tests,
  no fixture changes for it yet.
- **Item progress:** a: ✅ verifier PASS 2026-07-17 | b: ✅ verifier PASS 2026-07-17 | c: ✅ verifier PASS 2026-07-17 | d: ✅ verifier PASS 2026-07-17 | e: ☐ in progress
- **Last full `pytest` result:** 67/67 passing (2026-07-17; 59 after item (c) + 8 E2E fixture tests)
- **Last verifier verdict:** PASS on item (d), 2026-07-17
- **Next action:** Item (e) — generalize code/value-list extraction to every
  multi_code field, bounded per section; uniform Excel//preview//edit handling;
  extend generator with box_14 + one other multi-code box fixture (NEW file, never
  overwrite committed fixtures).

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

## Lessons

- 2026-07-17: Previous run was interrupted (out of credits) mid-item with the fix +
  test already written but unverified AND an out-of-scope `.gitignore` edit that
  deleted the `!tests/pdfs/*.pdf` exception item (d) requires → on resume, always
  `git diff` first and revert anything not belonging to the active item before
  verifying (the .gitignore change was reverted 2026-07-17).
- 2026-07-17: Fix existed before its test was seen failing → verified RED honestly by
  `git stash push -- app.py static/js/app.js`, running the new test (failed at the
  `file_id` assertion), then `git stash pop`. Do this whenever code precedes test.
