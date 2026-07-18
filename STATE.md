# STATE — K-1 Extractor Autonomous Loop

Read this file at the START of every loop run. Update it at the END of every run
(and after any verifier verdict). Keep it short and factual — this is working memory,
not a journal. Date every entry `YYYY-MM-DD`. Never delete Lessons.

## Current status

- **Active item:** (a) complete — awaiting user go-ahead before starting (b)
- **Item progress:** a: ✅ verifier PASS 2026-07-17 | b: ☐ not started | c: ☐ not started | d: ☐ not started | e: ☐ not started
- **Last full `pytest` result:** 52/52 passing (2026-07-17; 51 baseline + 1 new adversarial /edit test)
- **Last verifier verdict:** PASS on item (a), 2026-07-17
- **Next action:** Item (b) — Box 20 inline edit per-code save. Do NOT start until user confirms.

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

## Lessons

- 2026-07-17: Previous run was interrupted (out of credits) mid-item with the fix +
  test already written but unverified AND an out-of-scope `.gitignore` edit that
  deleted the `!tests/pdfs/*.pdf` exception item (d) requires → on resume, always
  `git diff` first and revert anything not belonging to the active item before
  verifying (the .gitignore change was reverted 2026-07-17).
- 2026-07-17: Fix existed before its test was seen failing → verified RED honestly by
  `git stash push -- app.py static/js/app.js`, running the new test (failed at the
  `file_id` assertion), then `git stash pop`. Do this whenever code precedes test.
