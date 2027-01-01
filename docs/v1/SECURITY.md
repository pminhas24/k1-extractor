# K-1 Extractor — Security Review & GitHub Safety Checklist

## 1. Secrets Audit

Every source file was scanned for hardcoded credentials, API keys, tokens, passwords, personal data, SSNs, and EINs.

| File | Finding |
|---|---|
| `app.py` | **Clean.** Secret key reads from environment variable first: `os.environ.get("FLASK_SECRET", os.urandom(24))`. Falls back to a fresh random 24 bytes per process start. No hardcoded secret. |
| `client_files.py` | **Clean.** Temp folder handling only. |
| `page_images.py`, `saved_work.py`, `checks.py`, `compare.py` | **Clean.** Page pictures in memory, the saved-work file, warnings and the comparison. |
| `calibrate.py` | **Clean.** No credentials. Reads only from local filesystem. |
| `requirements.txt` | **Clean.** Dependency list only. |
| `extractor/models.py` | **Clean.** Data classes only. |
| `extractor/field_map.py` | **Clean.** IRS label strings and metadata only. No personal data. |
| `extractor/fingerprint.py` | **Clean.** Vendor name strings and a year regex. |
| `extractor/page_grouper.py` | **Clean.** Page grouping logic only. |
| `extractor/field_extractor.py` | **Clean.** Regex patterns and coordinate math. |
| `extractor/coordinate_validator.py` | **Clean.** Reads from `config/` at runtime; no hardcoded values. |
| `extractor/orchestrator.py` | **Clean.** Orchestration logic only. |
| `excel/workbook_builder.py` | **Clean.** Spreadsheet construction and color constants. |
| `templates/index.html` | **Clean.** Static HTML structure. No embedded data. |
| `static/js/app.js` | **Clean.** Client-side UI logic, no credentials. `localhost:5000` is a local address, not a secret. |
| `static/css/app.css` | **Clean.** Stylesheet only. |
| `tests/conftest.py` | **Clean.** Synthetic word dicts with no real data. |
| `tests/test_models.py` | **Contains fake data (intentional).** Uses `"John Smith"`, `"12-3456789"`, `"ABC Partners LLC"`, `"98-7654321"` as test fixtures. These are obviously synthetic (all-zero EINs are not valid IRS numbers). Safe to push. |
| `tests/test_orchestrator.py` | **Clean.** Mock-only data, no real EINs or SSNs. |
| `tests/test_routes.py` | **Clean.** Uses `"45,230"` as a dollar amount. No personal data. |
| `tests/test_workbook_builder.py` | **Contains fake data (intentional).** Same synthetic names/EINs as test_models.py. Safe to push. |
| `tests/test_field_map.py` | **Clean.** Field key names only. |
| `tests/test_field_extractor.py` | **Clean.** Synthetic word coordinates. |
| `tests/test_coordinate_validator.py` | **Clean.** Uses a tmp_path fixture; no real data. |
| `tests/test_page_grouper.py` | **Clean.** Synthetic word lists. |
| `tests/test_fingerprint.py` | **Clean.** Vendor name strings and year numbers only. |
| `config/.gitkeep` | **Clean.** Empty placeholder. |
| `docs/` | **Clean.** Architecture and planning documents. No credentials. |

**Summary:** No real secrets, API keys, passwords, or credentials found anywhere in the codebase.

---

## 2. The 3 Test PDF Files

The test PDF files use the following synthetic identifiers:

- SSNs: `000-12-3456`, `000-23-4567`, `000-34-5678`
- EIN: `00-1234567`

**Are these safe to push to GitHub?**

**Recommendation: Yes, with confidence.**

**Reasoning:**

1. **The SSNs are provably fake.** The IRS does not issue SSNs beginning with `000`. Any modern identity-fraud filter, background check service, or SSN validator would immediately reject `000-XX-XXXX` as invalid. They cannot be used for identity theft.

2. **The EIN is provably fake.** EINs beginning with `00` are not issued by the IRS. `00-1234567` is a recognized test/dummy format.

3. **The PDFs exist solely to test extraction logic.** They contain no real person's information. The partner names in them should also be synthetic (e.g., "Test Partner LLC", "Sample Individual").

4. **Precedent:** The IRS itself publishes sample Schedule K-1 forms with `000-00-0000` SSN placeholders in public instructions.

**However:** Before pushing, confirm by opening each test PDF and verifying that no real name, address, or valid SSN/EIN appears. If the PDFs were generated from a real client's K-1 as a starting template (even with numbers changed), there may be residual metadata (creator, author, modification date) that could be sensitive. Run `pdfplumber` or a metadata viewer to check.

---

## 3. Recommended `.gitignore`

Create this file at the project root before your first push:

```gitignore
# Python
__pycache__/
*.py[cod]
*.pyo
*.pyd
.Python
*.egg-info/
dist/
build/
.eggs/

# Virtual environments
venv/
.venv/
env/
.env/

# Environment variables
.env
.env.*
*.local

# Testing
.pytest_cache/
.coverage
htmlcov/

# Claude Code / IDE
.claude/
.vscode/
.idea/

# Uploaded PDFs (temp files from the app)
# The app writes to OS temp dirs, not the project folder,
# so this is a safeguard against accidental manual copies.
*.pdf
!tests/pdfs/*.pdf

# Generated Excel exports
*.xlsx
*.xls

# Calibration files — these are derived from potentially real client PDFs
# and should be generated locally, not committed
config/bounds_*.json

# macOS
.DS_Store

# Windows
Thumbs.db
desktop.ini
```

**Critical exclusions explained:**

- `config/bounds_*.json` — these JSON files are generated by running `calibrate.py` on actual client K-1 PDFs. Even though they contain only coordinate ranges (no actual field values), they represent a fingerprint of the form layout from real client documents. Do not commit them.
- `*.pdf` with a `!tests/pdfs/*.pdf` exception — keeps test PDFs in while blocking any accidental inclusion of client PDFs. Adjust the exception path to wherever your test PDFs actually live.
- `.claude/` — Claude Code stores conversation state and memory here. Should not be committed to a shared repository.
- `.env` — if you ever add a `FLASK_SECRET` environment variable to a `.env` file, this prevents it from being committed.

---

## 4. Flask Security — localhost vs. Multi-User

**Is it safe for single-user local use?** Yes. The server listens on `127.0.0.1` only, so other computers can't reach it, and `debug=False` is set.

**Other websites open in the same browser** can't use it either. `app.py` (`_refuse_other_sites`) checks every request before anything else runs:

- **Host** must be `127.0.0.1` or `localhost` with the port the app is really listening on. Anything else gets a 403. This stops DNS rebinding, where a website points its own name at `127.0.0.1` to read what the app shows.
- **Origin** on every POST must be the app's own page. Another site, another port, `https` or `null` gets a 403. This stops a website from sending the app edits, uploads or a reset.
- A POST with no `Origin` is accepted unless `Sec-Fetch-Site` says it came from another site. Browsers send `Origin` with every POST; the only callers without one are programs already running on this computer, such as the exe smoke test.

**What this does not cover:** another program running on the same computer, under any account, can send requests to the port. It would need the session cookie to see any K-1.

**Browser cache:** every response says `Cache-Control: no-store`, so the browser does not keep pages or values on disk. The Excel file you download is yours to look after.

**What would need to change before hosting this for multiple users:**

| Issue | Current State | Required Change |
|---|---|---|
| HTTPS | None — plaintext HTTP | Add TLS via nginx reverse proxy or a certificate via `ssl_context` |
| Authentication | None | Add login (Flask-Login, OAuth, or Basic Auth) |
| Session isolation | UUIDs in a module-level dict | Use a real session store (Redis, database) |
| Rate limiting | None | Add Flask-Limiter on `/upload` and `/extract` |
| File upload limits | Not set | Add `MAX_CONTENT_LENGTH` to Flask config |
| Concurrent users | Single-process threading | Switch to Gunicorn with multiple workers |
| CSRF protection | Host and Origin checks for the local address | Add CSRF tokens; allow the real host name |
| Input validation | `secure_filename` on upload; `request.json` guard on `/extract` and `/edit` | Nothing more for `/edit`: it refuses unknown fields and checks lengths |

**Untrusted PDF text:** K-1 PDFs and their filenames come from other people. `static/js/app.js` escapes values and filenames (`escapeHtml`) before they go into `innerHTML`, and `excel/workbook_builder.py` writes text starting with `=` as text, so a crafted PDF can't run a script in the app or a formula in the workbook. Covered by `tests/test_untrusted_text.py`.

**SSNs and EINs in exports:** by default the export contains them. On the Export screen, unticking either one under "Let me choose" leaves it out of the whole file, not just hidden; `tests/test_export_layouts.py` searches every part of the saved files for the numbers. File and tab names never contain them.

**`/edit`:** an unknown `field_key` is refused (404), so a request can't add keys to the results. Values, letter codes and the tax year are checked for length and shape (400), with the same limits as a saved-work file.

---

## 5. Data Handling — Temp Files

`client_files.py` handles every uploaded PDF. Each run of the app has one folder, `k1-extractor-…`, in the system's temp folder (on Windows `C:\Users\<username>\AppData\Local\Temp\`).

**When a PDF is deleted:**

| When | What is deleted |
|---|---|
| Its extraction ends, also when it fails | That PDF, before the next one is read |
| **Start over**, or a new batch of files | Uploaded PDFs that were never read |
| The app closes normally | The run's whole folder |
| The app starts | Folders of earlier runs that were cut short |

The last row is the one that counts when the console window is closed, the computer loses power or the app crashes: no exit code runs then, so nothing depends on it.

**Only the app's own folders are touched.** At startup a folder is deleted only if its name starts with `k1-extractor-`, it is a real folder and not a link, and it holds the app's marker file with the exact expected text, not locked by a running copy of the app. A second copy running at the same time keeps its files.

**openpyxl** writes each sheet, client values included, to a temp file while it builds the Excel file. The app sends those to the same folder.

**Limits:**

- A PDF uploaded just before the app is killed stays on disk until the app starts again.
- If another program holds a PDF open, the app tries for 2 seconds, then again at each upload and at the next start.
- Deleting is not secure erasing: recovery software may still find deleted files. Use full-disk encryption (BitLocker or FileVault) on a computer that holds client files.
- Versions before 1.0 left PDFs in folders named like `tmpab12cd34`. Many programs use such names, so the app can't tell which are its own and leaves them alone. If you used an earlier version with real files, clear the temp folder once by hand (Windows: Settings → System → Storage → Temporary files).
- Values and corrections are held in memory only and are gone when the app closes, unless you save your work.

Covered by `tests/test_client_files.py`.

### Page pictures

The page beside the values is a picture drawn from the PDF just before the PDF is deleted (`page_images.py`).

- Pictures are kept **in memory only**. None is written to disk, and the browser is told not to store them (`Cache-Control: no-store`).
- They are dropped at **Start over**, when new files are read, when saved work is opened, and when the app closes.
- All pictures together take at most 200 MB. Above 150 MB, no more attachment pages are kept, so the forms themselves have room. A page that isn't kept is named as such.
- A page is served only for the K-1 it belongs to. One partner's K-1 can't open another partner's page from the same PDF.

Windows may still write memory to its page file. Disk encryption covers that too.

### The saved-work file

**"Save my work"** downloads one `.k1work` file (JSON text, `saved_work.py`).

- **It holds client data, with full SSNs and EINs, and is not encrypted.** The app says so beside the button. Protect it like the K-1s themselves.
- It has values, corrections, warnings, reviewed marks and the PDFs' names. It has no PDFs, page pictures or paths of your computer.
- The browser saves it to its download folder. The app keeps no copy and never deletes yours.

**An opened file is not trusted.** The app checks its size (at most 50 MB), format version, structure, every type, every field name and the length of every text before it takes anything over. Anything unexpected refuses the whole file, and the K-1s that were open stay as they are. IDs in the app are made new, and nothing in the file is used as a path. The text is shown as text, never as HTML, and never becomes a formula in Excel or CSV. The file is read from memory, without a temporary copy. Last year's file in **Compare** goes through the same check.

The check is about safety, not truth: someone who edits the file with care can change a value in it. There is no signature.

Covered by `tests/test_page_view.py`, `tests/test_saved_work.py` and `tests/test_features_together.py`.

---

## 6. Dependency Audit

```
flask==3.0.3
pdfplumber==0.11.4
openpyxl==3.1.5
pytest==8.2.2
```

All four packages are pinned to specific versions, which is correct for a reproducible installation.

| Package | Version | Status |
|---|---|---|
| Flask | 3.0.3 | Current stable at time of development. Flask 3.x line is actively maintained. No known CVEs in 3.0.3. |
| pdfplumber | 0.11.4 | Pure Python on top of pdfminer.six. It brings `pypdfium2` and `Pillow`, which have native code; see below. |
| openpyxl | 3.1.5 | Current stable. Writes `.xlsx` files; no network access. No known CVEs in this version. |
| pytest | 8.2.2 | Current stable at time of development. Test-only dependency; does not ship in any production artifact. |

**Concerns:**
- None of these packages have known CVEs at the versions pinned.
- pdfplumber depends on `pdfminer.six`, `Pillow` and `pypdfium2`. These are not pinned in `requirements.txt`, so an install takes their latest compatible versions. For production use, pin the full dependency tree with `pip freeze > requirements-lock.txt`.
- **Since 1.1 the app draws each uploaded PDF with PDFium** (through `pypdfium2`) and stores the picture with Pillow. Both are native code, and PDFium has had security fixes for specially made PDFs. A harmful PDF could try to use such a bug with the rights of the person running the app; there is no sandbox around it. Open only PDFs you would open in a PDF reader, and rebuild the exe with current versions of both for each release.
- Flask 3.x requires Werkzeug 3.x. `secure_filename` from Werkzeug is used correctly on upload.

**Recommendation:** Before hosting for multiple users, run `pip audit` (install with `pip install pip-audit`) to check for CVEs across the full dependency tree including transitive dependencies.

---

## 7. GitHub Push Checklist

Work through this checklist top to bottom before running `git push`.

- [ ] **`.gitignore` is in place** — the file from Section 3 above is committed.
- [ ] **`config/bounds_*.json` is not staged** — run `git status` and confirm no `config/bounds_*.json` files appear. If they do, run `git rm --cached config/bounds_*.json` and confirm they appear in `.gitignore`.
- [ ] **No `.env` file is staged** — `git status` should show no `.env` file.
- [ ] **Test PDFs contain only fake data** — open each PDF in the `tests/` folder. Verify no real client name, valid SSN (anything other than `000-XX-XXXX`), or valid EIN appears.
- [ ] **No real PDFs in the project folder** — `git status` should show no `.pdf` files outside of `tests/pdfs/` (or wherever your test PDFs live). If any real client PDFs were accidentally placed in the project directory, remove them now.
- [ ] **No Excel exports staged** — `git status` should show no `.xlsx` files.
- [ ] **`app.secret_key` is not hardcoded** — confirm `app.py` reads `os.environ.get("FLASK_SECRET", os.urandom(24))` and there is no string literal secret.
- [ ] **`debug=False` in `app.run()`** — confirm `app.run(...)` in `app.py` has `debug=False` and `host="127.0.0.1"`.
- [ ] **`.claude/` is excluded** — confirm `.claude/` is in `.gitignore` and not staged.
- [ ] **Run the full test suite** — `python -m pytest tests/ -v` should show every test passing before push.
- [ ] **Check `git diff --staged`** — do a final review of exactly what is about to be committed.
