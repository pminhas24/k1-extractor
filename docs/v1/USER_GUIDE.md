# K-1 Extractor — Installation & User Guide

## Section 1: Quick Start — the Windows App (K1Extractor.exe)

The easiest way to use K-1 Extractor on Windows is the single-file app, `K1Extractor.exe`. It needs **no Python, no installation and no internet connection**. Everything runs on your own computer and no data leaves it.

### Step 1: Get K1Extractor.exe

- If someone set up the tool for you, they will give you `K1Extractor.exe` (for example on a shared drive).
- If you have access to the project on GitHub: open the repository, click **Actions**, open the latest successful **CI** run for the `main` branch, and under **Artifacts** download **K1Extractor-windows**. GitHub downloads it as a zip file. Right-click the zip, choose **"Extract All..."**, and you will find `K1Extractor.exe` inside.

Save `K1Extractor.exe` anywhere you like, such as your Desktop.

### Step 2: Start it

1. Double-click `K1Extractor.exe`.
2. The first time, Windows may show a blue box saying **"Windows protected your PC"**. This appears because the app is not signed by a publisher, not because anything is wrong. If you got the file from a source you trust, click **More info**, then **Run anyway**.
3. A black console window opens and shows a line like `K-1 Extractor starting at http://127.0.0.1:5000`.
4. After a second or two your web browser opens to that address and you see the K-1 Extractor upload screen.

💡 **Tip:** If the browser doesn't open by itself, copy the address shown in the black window (it starts with `http://127.0.0.1:`) into your browser. If port 5000 is busy, the app picks another free port automatically, so always use the address the window shows.

### Step 3: Use it

Follow **Section 6: Using the Tool — Step by Step** below. It is the same for the app and for the Python version.

### Step 4: When you're done

Close the black console window. That stops the tool. Any results you haven't exported are discarded, so download your Excel file first.

⚠️ **Important:** Keep the black window open while you work. Closing it stops the tool even if the browser tab is still open.

**On a Mac, or if you'd rather run from the source code,** use the Python setup in Sections 3 to 5 instead.

---

## What This Tool Does

K-1 Extractor reads your Schedule K-1 PDF files and automatically pulls out the numbers — partner names, EINs, Box 1 income, Box 5 interest, Box 20 codes, capital accounts, and every other field on the form. It does this for as many K-1s as you give it at once, and a single PDF that contains several partners' K-1s produces one row per partner.

When it's done, it creates an Excel file. That file has one row per partner, so you can see all your K-1 data side by side in a single spreadsheet — instead of opening each PDF one at a time and typing numbers by hand.

---

## Section 2: What You Need to Run From Source (Python)

You only need this section if you are **not** using `K1Extractor.exe` (for example on a Mac).

- A computer running **Windows 10, Windows 11, or Mac** (macOS 11 or newer)
- An internet connection for the **one-time setup only** — after that, everything runs offline
- Your **K-1 PDF files** saved in a folder on your computer
- About 15 minutes for the first-time setup

⚠️ **Important:** This tool works only with K-1 PDFs that were created by tax software (Drake, UltraTax, ProConnect, Lacerte, etc.). If your K-1s were **scanned on a scanner**, the tool cannot read them — it needs the original digital PDF, not a photo of the form.

💡 **Fillable PDFs:** A K-1 that was typed into a fillable PDF form and saved works too. If the tool can't read the form's fields, it tells you in the "Check these by hand" list: open the PDF, print it to a new PDF ("Microsoft Print to PDF" or "Save as PDF"), and upload that copy.
---

## Section 3: One-Time Installation From Source (Windows)

### Step 1: Install Python

Python is the programming language this tool is built with. You need to install it once.

1. Open your web browser and go to: **https://www.python.org/downloads/**
2. Click the big yellow button that says **"Download Python 3.x.x"** (the exact version number doesn't matter — anything 3.11 or newer is fine).
3. The file `python-3.x.x-amd64.exe` will download to your Downloads folder.
4. Double-click that file to open the installer.

⚠️ **Important — do not skip this step:** On the first installer screen, check the box at the bottom that says **"Add Python to PATH"** before clicking anything else. If you miss this, the tool will not work.

5. Click **"Install Now"**.
6. When it says "Setup was successful", click **Close**.

**Verify Python installed correctly:**
1. Press the **Windows key**, type `PowerShell`, and press Enter. A blue window opens.
2. Type this and press Enter:
   ```
   python --version
   ```
3. You should see something like `Python 3.12.3`. If you see that, Python is installed correctly.

💡 **Tip:** If you see `"python is not recognized"`, the PATH checkbox was not checked. Uninstall Python from Windows Settings, then reinstall it and make sure to check that box.

---

### Step 2: Get the K-1 Extractor Files

You will receive the K-1 Extractor source code as a folder: copied from a shared drive, or downloaded from the GitHub repository with **Code → Download ZIP** (the repository is private, so you need access to it).

If you received a **zip file:**
1. Find the zip file in your Downloads folder.
2. Right-click it and choose **"Extract All..."**
3. Choose where to save it (your Desktop is fine) and click **Extract**.
4. Open the extracted folder. You should see files including `app.py`, `requirements.txt`, and folders called `extractor`, `excel`, etc.

---

### Step 3: Open a Terminal in the Project Folder

You need to open a command window inside the K-1 Extractor folder.

1. Open **File Explorer** and navigate to the K-1 Extractor folder.
2. Hold **Shift** and **right-click** on an empty space inside the folder (not on a file).
3. Choose **"Open PowerShell window here"** from the menu. A blue window opens.

💡 **Tip:** The blue window is called PowerShell (or a terminal). It is how you type commands to your computer. You only need it for setup — after that, you won't need to use it very often.

---

### Step 4: Install the Tool's Dependencies

In the PowerShell window, type this exactly and press Enter:

```
pip install -r requirements.txt
```

You will see a lot of text scroll by as it downloads and installs packages. This is normal.

**What success looks like:** The last line will say something like:
```
Successfully installed flask-3.0.3 pdfplumber-0.11.4 openpyxl-3.1.5 ...
```

**What an error looks like:** You may see red text or a line saying `"ERROR: ..."`. The most common cause is that Python was not added to PATH (see Step 1). If you see an error, try closing the PowerShell window, then reopening it, and running the command again. If it still fails, see Section 8: Troubleshooting.

⚠️ **Important:** You need an internet connection for this step. After it completes, the tool works offline.

---

## Section 4: One-Time Installation From Source (Mac)

### Step 1: Install Python

Macs come with an older version of Python. You need a current version (3.11 or newer).

**Check if you already have a current Python:**
1. Open **Terminal** (press Cmd + Space, type `Terminal`, press Enter).
2. Type this and press Enter:
   ```
   python3 --version
   ```
3. If you see `Python 3.11.x` or higher, skip ahead to Step 2.

**Install Python using Homebrew (recommended):**

1. In Terminal, paste this and press Enter:
   ```
   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
   ```
   This installs Homebrew, a Mac package manager. Follow any on-screen prompts (you may be asked for your Mac password).

2. After Homebrew installs, type this and press Enter:
   ```
   brew install python
   ```

3. Verify it worked:
   ```
   python3 --version
   ```
   You should see `Python 3.x.x`.

**Alternative — download directly:**
Go to **https://www.python.org/downloads/**, download the macOS installer, and run it.

---

### Step 2: Get the K-1 Extractor Files

Same as Windows Step 2. If you received a zip file, double-click it to extract it. Move the folder somewhere convenient (your Desktop or Documents folder).

---

### Step 3: Open a Terminal in the Project Folder

1. Open **Finder** and navigate to the K-1 Extractor folder.
2. Right-click the folder and choose **"New Terminal at Folder"**.
   - If you don't see that option, go to **System Settings → Privacy & Security → Developer Tools** and enable Terminal.
   - Alternatively: open Terminal, type `cd `, then drag the K-1 Extractor folder into the Terminal window and press Enter.

---

### Step 4: Install the Tool's Dependencies

In the terminal window, type this and press Enter:

```
pip3 install -r requirements.txt
```

Wait for it to finish. Success looks like:
```
Successfully installed flask-3.0.3 pdfplumber-0.11.4 ...
```

---

## Section 5: Starting the Tool From Source (Every Time You Use It)

### Step 1: Open a Terminal in the Project Folder

Follow the same steps as Section 3 (Windows) or Section 4 (Mac) to open a PowerShell or Terminal window inside the K-1 Extractor folder.

### Step 2: Start the Server

Type this and press Enter:

```
python app.py
```

(On Mac, use `python3 app.py` if `python app.py` doesn't work.)

### Step 3: The Browser Opens Automatically

After about a second, your default web browser will open to the address printed in the terminal (usually `http://127.0.0.1:5000`) and you'll see the K-1 Extractor interface.

💡 **Tip:** If the browser doesn't open on its own, copy the address printed in the terminal into your browser. If port 5000 is busy, the tool picks another free port automatically and prints that address instead.

### Step 4: When You're Done

Go back to the PowerShell or Terminal window and press **Ctrl + C**. This stops the tool. You can then close the terminal window.

⚠️ **Important:** If you close the terminal window without pressing Ctrl + C first, the tool may keep running in the background. It does no harm, and the next start simply picks another free port.

---

## Section 6: Using the Tool — Step by Step

The tool has four screens. You move through them in order: Upload → Processing → Preview → Export.

---

### Screen 1: Upload

This is the screen you see when you first open the tool.

**To add your K-1 PDFs:**

You can add files in any of three ways:

**Option A — Drag and drop:**
Open File Explorer (Windows) or Finder (Mac), find your K-1 PDF files, select them, and drag them into the dashed box in the browser window.

**Option B — Browse Files:**
Click **"Browse Files"** and select one or more PDF files using the normal file picker.

**Option C — Browse Folder:**
Click **"Browse Folder"** and select a folder. The tool will find all PDFs inside that folder automatically.

💡 **Tip:** Folder upload works best in **Google Chrome** or **Microsoft Edge**. It may not work in Firefox or Safari.

Once you add files, they appear in a list below the upload box. You can add more files by repeating any of the above steps — they accumulate in the list.

When you're ready, click the blue **"Process"** button.

---

### Screen 2: Processing

This screen shows the status of each file as it is being processed.

Each K-1 file will show one of these status badges:

| Badge | Meaning |
|---|---|
| **Pending** (gray) | Waiting to start |
| **Extracting** (blue) | Being processed right now |
| **Done** (green) | Processed cleanly — no issues |
| **Warning** (amber) | Processed, but one or more fields need a check by hand (see "Check these by hand" on the Preview screen) |
| **Error** (red) | Could not be processed |

Processing typically takes 1–3 seconds per PDF. When all files show Done, Warning, or Error, the **"View Results"** button becomes clickable.

**If a file shows Error:**
The most common causes are:
- The PDF is **password-protected** — open it in Acrobat, remove the password, and re-run.
- The PDF is a **scanned image** — this tool cannot read scanned K-1s.
- The file is **corrupted** — try re-exporting it from your tax software.

Files with errors will not appear in the final Excel output (only their error is logged).

Click **"View Results"** to continue.

---

### Screen 3: Preview & Filter

This screen shows a table with one row per partner. Each column is a field from the K-1.

**Column filter checkboxes:**
At the top of the screen, checkboxes let you show or hide specific fields. By default, you see: Partner Name, Partnership, Year, Box 1, Box 5, Box 9a, Box 12, Box 20, and Capital (Ending). Uncheck any box to hide that column from the preview table.

💡 **Tip:** The checkboxes only affect what you see in the preview. The exported Excel always includes all fields regardless of what's checked here.

**Reading the table:**

- **White cells** — a value was extracted. Hover over a cell to see its confidence label.
- **Amber (yellow-orange) cells** — the tool is less certain, or could not read the value. Review these before exporting.
- **Grayed-out dashed cells showing "—"** — the field was blank on the K-1 form (not filled in by the partnership). This is normal and expected.

**"Not calibrated" banner:** If you see a blue **Not calibrated** note above the table, there is no calibration file for this tax year, so the tool has not checked that each value came from the expected spot on the form. The values are still extracted the same way; they are just labelled "Not calibrated" instead of "high" confidence. Compare a few against the PDF. To turn the checks on, see "How `calibrate.py` Generates `bounds_YYYY.json`" in TECHNICAL.md.

**"Check these by hand" list:** Below the table, an amber box lists anything the tool wants you to look at, with the partner's name. For example, on the 2025 K-1 the general or limited partner question is **Item G**, answered with two checkboxes. If neither box is marked, both are marked, or the boxes can't be read, the Partner Type cell is left empty and amber and the list tells you to check Item G on the PDF. The tool never guesses this value. Type the correct value into the cell. A missing name or SSN/TIN is also listed here; the tool leaves it blank and doesn't guess from nearby text.

**Correcting a value:**
Click directly on any cell to edit it. Type the correct value and click somewhere else (or press Tab). The cell turns green to confirm your edit was saved. Clicking into a cell and away again without changing it saves nothing, and a blank cell's "—" is never saved as a value, so the warning stays until you enter something. Correcting a flagged value (for example Partner Type after an Item G warning) also clears its amber color and removes its line from the "Check these by hand" list and the Excel Warnings sheet.

⚠️ **Important:** Edits made here are saved for the current session only. If you start over or close the browser, they are lost. Make your corrections before clicking Export.

Click **"Export to Excel"** when you're ready.

---

### Screen 4: Export

This screen confirms your workbook is ready.

Click **"Download Excel"**. Your browser will download a file called `k1_export.xlsx`.

The file saves to your browser's default download location — usually your **Downloads** folder.

To open it, double-click `k1_export.xlsx` in File Explorer (Windows) or Finder (Mac). It opens in Microsoft Excel.

**To start a new batch:**
Click **"Start Over"** to go back to the Upload screen and process a new set of K-1s.

---

## Section 7: Understanding the Excel Output

The Excel file has multiple sheets (tabs at the bottom). Here is what each one contains.

### The "Analysis" Sheet

This is the main sheet. One row per partner, one column per K-1 field. Use this sheet for:
- Sorting partners by any field (click a column header and use Excel's sort button)
- Filtering to show only partners with a specific value
- Cross-partner comparisons

Amounts are real numbers, so you can sum and sort them; negatives show in parentheses. EINs, SSNs and the tax year are text. Boxes with letter codes (such as Box 20) show all codes in one text cell here; each partner's own sheet lists every code as a separate number.

Row colors:
- **Green** — all fields extracted cleanly
- **Amber** — one or more fields were low confidence (check those values)
- **Red** — an error occurred (this partner's data may be incomplete)

### The "Summary" Sheet

A quick overview. One row per partner showing: Partner Name, Partner EIN, Partnership Name, Tax Year, number of Warnings, number of Errors.

If there was no calibration file, the first row is a note that starts with **"Not calibrated"**.

Use this sheet for a quick triage — sort by Warnings descending to see which partners need review first.

### The Partner Sheets (one per partner)

Each partner has their own sheet named after them (e.g., "John Smith", "ABC Trust"). This sheet shows every K-1 field for that partner in a vertical layout that mirrors the IRS form's section order.

Use these sheets when you need to look up a specific partner's full detail, rather than doing cross-partner analysis.

The **Confidence** column labels every value: **High**, **Low (check)**, **Not found**, **Not calibrated** (no calibration file, so the position wasn't checked), or **Corrected by hand** (you typed it in on the Preview screen).

Amber cells on this sheet mean the same thing as in the Analysis sheet — the value was extracted but confidence was low, or it could not be read. Verify against the original PDF. A value you corrected on the Preview screen is no longer amber.

### The "Warnings" Sheet

A log of every warning (low-confidence fields, fields that couldn't be read such as Item G, missing identity fields) and every error across all partners. Columns: Source File, Field, Issue.

Use this sheet as your review checklist. Work down the list, open the original PDF for each flagged field, and confirm or correct the value.

**What "Warnings" means:**
A warning does not mean the value is wrong. It means the tool extracted a value but could not verify that it came from exactly the right location on the form. In most cases the value will be correct. The warning is a prompt to double-check.

**What to do if a value looks wrong:**
1. Open the original PDF.
2. Find the field manually.
3. Go back to the Preview screen (click "Start Over" to re-upload if needed) and correct the value.
4. Re-export.

---

## Section 8: Troubleshooting

**"The browser didn't open"**
Copy the address shown in the black console window (app) or the terminal (Python), which starts with `http://127.0.0.1:`, into your browser's address bar and press Enter. The tool should appear.

---

**"Windows protected your PC" when starting K1Extractor.exe**
The app isn't signed by a publisher, so Windows SmartScreen warns about it. If you got the file from a source you trust, click **More info**, then **Run anyway**. You only need to do this once per copy of the file.

---

**"`pip` is not recognized as a command"**
Python was not added to PATH during installation.

Fix on Windows:
1. Uninstall Python from **Settings → Apps → Installed apps**.
2. Re-download Python from python.org.
3. Run the installer again. On the first screen, check **"Add Python to PATH"** before proceeding.
4. After reinstalling, open a **new** PowerShell window and try again.

---

**"A PDF shows as Error"**
The most common causes:
- **Password-protected PDF:** Open the PDF in Adobe Acrobat or your PDF viewer, go to File → Properties → Security, and remove the password protection. Then re-upload.
- **Scanned PDF:** If the K-1 was scanned on a physical scanner, the PDF is an image, not text. This tool cannot read image PDFs. Request a digital copy from the partnership or your tax software.
- **Corrupted file:** Try re-exporting the K-1 from your tax software and uploading the fresh copy.

---

**"All my values show as '—' (blank)"**
Your PDF is likely a scanned image. Open the PDF and try to select text by clicking and dragging. If you can't select any text, it's a scan. See the "Scanned PDF" note above.

---

**"Port 5000 is already in use"**

You don't need to do anything. If port 5000 is busy (usually an earlier run that is still open), the tool picks another free port and prints that address. Use the address shown in the console or terminal window. To free port 5000, close the earlier console window, or on Windows run `netstat -ano | findstr :5000` and then `taskkill /PID <that_number> /F`.

---

**"I see a 'No module named flask' error"**
The dependencies weren't installed, or they were installed in a different Python environment.

1. Make sure your PowerShell or Terminal window is open in the K-1 Extractor folder.
2. Run `pip install -r requirements.txt` again.
3. If that still fails on Mac, try `pip3 install -r requirements.txt`.

---

**"The tool ran fine but the Excel file is empty"**
This can happen if you clicked Export before the processing finished. Start over (click "Start Over"), re-upload your files, wait until all status badges show Done/Warning/Error, then export.
