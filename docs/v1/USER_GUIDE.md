# K-1 Extractor — Installation & User Guide

## Section 1: Quick Start — the Windows App (K1Extractor.exe)

The easiest way to use K-1 Extractor on Windows is the single-file app, `K1Extractor.exe`. It needs **no Python, no installation and no internet connection**. Everything runs on your own computer and no data leaves it.

### Step 1: Get K1Extractor.exe

- If someone set up the tool for you, they will give you `K1Extractor.exe` (for example on a shared drive).
- Or download it from the project's [Releases page](../../../../releases): on the project's GitHub page, click **Releases**, open the latest version, and under **Assets** click `K1Extractor.exe`. The release also lists the file's SHA-256, a fingerprint you can use to check the download: open PowerShell in the folder with the file and run `Get-FileHash K1Extractor.exe`. The result should match.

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

Close the black console window. That stops the tool. The temporary copies of your PDFs are already deleted by then; if the tool was stopped while still reading, it deletes the rest the next time it starts. Anything you haven't saved or exported is discarded, so click **Save my work** or download your Excel file first.

⚠️ **Important:** Keep the black window open while you work. Closing it stops the tool even if the browser tab is still open.

**On a Mac, or if you'd rather run from the source code,** use the Python setup in Sections 3 to 5 instead.

---

## What This Tool Does

K-1 Extractor reads Schedule K-1 (Form 1065) PDFs and pulls out the partnership and partner details, Boxes 1 to 21, the partner's shares (Item J), the liabilities, the capital account and Items M and N. It does this for as many K-1s as you give it at once, and one PDF can hold several partners' K-1s.

You check the values on screen, correct what needs it, and download an Excel file with your K-1s side by side. You can also save your work, open it again, and compare with last year.

**What it does not do:**

- It does not replace your review. Check every value against the PDF. "No warnings" means the tool noticed nothing, not that the K-1 is right.
- It does not read pictures of K-1s (scans and photos), statements or attachments, or K-1s of other forms (1120-S, 1041).
- It does not export to ProConnect or Lacerte, or to any other tax software. It only recognizes those names when they are printed on a K-1. The output is Excel, CSV and paper.

The full list of limits is in [RELEASE_NOTES_v1.1.md](../RELEASE_NOTES_v1.1.md). The version you have is shown at the top right of the app.

⚠️ **The first time you use it on real K-1s:** start with a few you have already entered by hand, and compare every box.

---

## Section 2: What You Need to Run From Source (Python)

You only need this section if you are **not** using `K1Extractor.exe` (for example on a Mac).

- A computer running **Windows 10, Windows 11, or Mac** (macOS 11 or newer)
- An internet connection for the **one-time setup only** — after that, everything runs offline
- Your **K-1 PDF files** saved in a folder on your computer
- About 15 minutes for the first-time setup

⚠️ **Important:** This tool needs digital PDFs with real text, such as the ones tax software makes. If a K-1 was **scanned**, the tool tells you to enter it by hand. If software added text to the scan (OCR), the tool reads that text and warns you to check every value. Ask for the original digital PDF if you can.

💡 **Fillable PDFs:** A K-1 that was typed into a fillable PDF form and saved works too. If the tool can't read the form's fields, it tells you in a warning: open the PDF, print it to a new PDF ("Microsoft Print to PDF" or "Save as PDF"), and upload that copy.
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

You will receive the K-1 Extractor source code as a folder: copied from a shared drive, or downloaded from the GitHub repository with **Code → Download ZIP**.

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

The tool has three steps, shown at the top of the page: **Upload → Review → Export**. You can click a finished step to go back to it.

---

### Step 1: Upload

**To add your K-1 PDFs,** drag them onto the large box, or click the box to choose them. To add every PDF in a folder, click **"Choose a whole folder instead"** (this works best in Google Chrome or Microsoft Edge).

Your files never leave this computer. The tool works on a temporary copy of each PDF and deletes the copy as soon as it has been read.

The files appear in a list with their size. Click **Remove** to take one out. Choosing the same file twice lists it once. Two different files that happen to share a name are both kept.

**To go on with work you saved earlier,** click **"Open saved work"** and choose the `.k1work` file. It takes the place of the K-1s that are open, and the tool asks first if you made corrections.

Click **"Read PDFs"** when the list is complete. A progress bar shows how far along it is, usually 1–3 seconds per PDF, and Review opens by itself at the end.

**If a PDF can't be read,** a message says so. The most common causes are:
- The PDF is **password-protected** — open it in Acrobat, remove the password, and add it again.
- The file is **damaged** — export it again from your tax software.

---

### Step 2: Review

Please check the values against the PDF before using them. The note at the top of the screen says this for every tax year.

**On the left** is the list of K-1s, with the partner, the partnership and a status (**Needs review**, **No warnings**, **Reviewed**, **Could not be read** or **Not supported**) and its form. Click one to open it. You can search by partner or partnership, and sort by name or by number of warnings. **"Needs review"** above the list shows only the K-1s with something to check.

**On the right** is the PDF page. Click a value and the place it was read is marked on the page. If the tool doesn't know the exact place, it marks nothing. Use **+** and **−** to zoom, and **<** and **>** to open the attachment pages. Turn off **"Show the PDF"** to get more room.

**In the middle** is the K-1 you opened, in sections: Partnership, Partner, Income, Deductions and other, Share of profit, loss and capital, Capital account, Liabilities, and Built-in gain or loss. You see the boxes that are filled in or flagged. Turn on **"Show empty boxes"** to see all of them.

**Warnings** are shown in amber beside the field they are about. Click the number of warnings (for example **"2 warnings"**) to jump to the first one, then use **Next** and **Previous**. For example, on the 2025 K-1 the general or limited partner question is **Item G**, answered with two checkboxes. If neither box is marked, both are marked, or they can't be read, the field is left empty with a warning. The tool never guesses.

**Checks:** the tool also warns when Boxes 4a and 4b don't add up to 4c, when Box 6b is more than 6a, when a final K-1 still has capital at the end, when the same K-1 is there twice, when one ID number comes with two names, and when tax years are mixed. These never change a value. A warning goes away when the values no longer disagree.

**Attachments:** the tool reads the K-1 form itself, not the statements that come with it. A warning at the top of the K-1 names those pages, for example "Pages 2 and 3 were treated as attachments". If a box says "STMT", its amount is on one of them: look it up and enter it by hand. If a page might be another K-1 but the tool can't tell, it says that too.

**Amounts the tool couldn't place:** a number printed near the boxes that isn't clearly in one of them gives a warning with the number and where it is. "See Stmt 24" is never read as 24: the box stays blank with a warning. Boxes that are really empty have no warning.

**Scanned K-1s:** the tool says **"This looks like a scan. Enter it by hand."** and shows every box empty, ready for you to type in. That warning stays, also after you fill in the boxes, so a scan never looks as if the tool read it. If only one page of a PDF is a scan, the warning names the page. If a scan has text added by software (OCR), the tool reads that text and warns you to check every value, because such text often has wrong digits. It can't recognize every such scan, so always check.

**Correcting a value:** click the value, type the right one, and press Enter or click somewhere else. It is saved and marked "Corrected by hand", and that field's warning goes away. Press Esc to put the old value back. Clicking into a value and away again without changing it saves nothing, so its warning stays.

Under a corrected value you see what was read from the PDF. **"Undo last correction"** takes back the last change of the K-1 that is open, and then the one before it.

**Tax year:** type four digits to correct it.

**Marking as reviewed:** click **"Mark as reviewed"** when you are done with a K-1. The top of the screen counts them, for example "12 of 40 reviewed". If you change a value later, the mark is cleared.

**Keyboard:**

| Keys | What they do |
|---|---|
| Alt + ↓ or ↑ | Next or previous K-1 |
| Alt + W | Next warning |
| Alt + R | Mark as reviewed, or take the mark away |
| Enter, Esc | Save the value you typed, or leave it as it was |
| Ctrl + Z | Undo the last correction |
| Ctrl + S | Save my work |

**Letter codes:** boxes such as Box 14 and Box 20 have one line for each code. If the PDF prints an amount without its letter, click **"Add a code"** and enter both.

**Capital account:** when you change one of its amounts, the total is checked again. The warning goes away when the numbers add up, shows the new totals when they still don't, and appears if your change makes a correct total wrong.

**Going back:** **Back** returns to Upload and keeps your files and corrections. If you don't change the files, going forward again brings you straight back. If you do change them, they have to be read again, and the tool asks before clearing any corrections.

**Saving your work:** **"Save my work"** downloads one file with the values, corrections, warnings and reviewed marks. Open it later from the Upload screen. The PDFs are not in it, so keep them: the tool can't show the pages of saved work.

⚠️ **Important:** The saved file holds client data and is **not encrypted**. Keep it where you keep the K-1s themselves.

⚠️ **Important:** Nothing is saved by itself. Save your work or download your Excel file before you close the tool.

---

### Comparing with last year

1. Last year, or now with last year's PDFs: read them, check them and click **"Save my work"**.
2. Read this year's PDFs, click **"Compare with last year"** on the Review screen, and open that file.

K-1s are matched by the partnership's EIN and the partner's SSN or TIN, never by name alone. K-1s without a match are listed with the reason. For the others you see last year, this year and the change. The tool points out boxes that were filled last year and are empty now, and a beginning capital account that isn't last year's ending one. While a comparison is open, the Excel file has a **Compare** tab.

---

### Step 3: Export

**Choose a layout:**

| Layout | What you get |
|---|---|
| **One sheet** | Fields go down the side and each K-1 is a column, four across. More K-1s continue below. |
| **A tab for each K-1** | One workbook with an overview first. Click a partner's name there to open their tab. |
| **A file for each PDF** | A separate Excel file for each PDF, downloaded as one zip. |

**Choose which fields show:**

- **Only fields with values** hides the fields that are empty.
- **All fields** hides nothing.
- **Let me choose** lets you tick the fields you want. **Select all** and **Clear** change them all at once.

Hidden fields are still in the file; see "Hidden rows" below. A field with a warning is never hidden.

**SSN/TIN and EIN are different.** If you untick one of these, the number is left out of the file completely: every sheet, the warnings, names, and the file's properties. If it also appears somewhere else, such as in the PDF's file name, it is replaced with "[left out]".

The number of visible and hidden fields is shown beside the download button. Your choices are remembered until you start over.

The file goes to your browser's download location, usually your **Downloads** folder.

**Other ways out:**

- **Download CSV** gives a plain table with one row for each K-1. It is not an import file for a tax program.
- **Print review sheets** opens a page with one sheet for each K-1: values, corrections and what is still to check.

Both hold only the fields that show, and leave out the same ID numbers as the Excel file.

**"Start over with new files"** clears the K-1s, your corrections and your export choices.

---

## Section 7: Understanding the Excel Output

**Hidden rows:** a note at the top says how many rows are hidden, for example "12 rows are hidden. Click the 2 at the top left to show them." The small **1** and **2** are to the left of column A. Click **2** to show every row and **1** to hide them again. In the one-sheet layout, a row that is empty is hidden only if it is empty for all the K-1s beside each other.

**Amounts** are real numbers, so you can add them up. Negative amounts are in parentheses. Withdrawals are always negative, such as (7,500), whether the PDF prints 7,500 or (7,500). Each letter code, such as Box 20 Z, has its own row. A dash (—) means the tool has no value for that box: it is empty on the K-1, or a warning says why it wasn't read.

**Status** tells you where a value came from:

| Status | Meaning |
|---|---|
| **Read from PDF** | The tool read it from the PDF. Please still check it. |
| **Check** (amber) | There is a warning about it. Look at the PDF. |
| **Corrected by hand** | You typed it on the Review screen. |

In the one-sheet layout, the status is for the whole K-1. A single value to check is amber, and a corrected one is bold green.

**The Totals sheet** is there when you have more than one K-1. It adds up each box for all K-1s and for each partnership. Only amounts that were read clearly or typed by hand are added. The last columns say how many K-1s were left out because the box was blank or unclear. In the zip with a file for each PDF, the totals are in `Summary.xlsx`.

**The Warnings sheet** is your checklist. Each row has the file, the partner, the field and what to check. It always lists every warning. A PDF that could not be read is listed here too.

A warning doesn't mean the value is wrong. It means the tool wasn't sure, so compare it with the PDF. If it is wrong, go back to Review, correct it, and download again.

**Printing:** every sheet fits one page wide.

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

**"A PDF could not be read"**
The most common causes:
- **Password-protected PDF:** Open the PDF in Adobe Acrobat or your PDF viewer, go to File → Properties → Security, and remove the password protection. Then re-upload.
- **Corrupted file:** Try re-exporting the K-1 from your tax software and uploading the fresh copy.

---

**"This looks like a scan. Enter it by hand."**
The PDF is a picture of a K-1, not text. To check, open it and try to select some text by dragging over it. If you can't, it is a scan. Ask the partnership for a digital copy, or type the values in on the Review screen.

---

**"No page in this PDF looks like the first page of Schedule K-1 (Form 1065)"**
The PDF may be another form, only the attachments, or a K-1 with an unusual layout. Nothing was read, so that no wrong value ends up in your file. If it is a K-1, enter it by hand.

---

**"This is a Schedule K-1 for Form 1120-S"** (or 1041)
The tool reads only Form 1065 K-1s. Nothing was read from it, so enter it by hand in your tax software.

---

**"This saved-work file is damaged or was changed outside the app"**
The tool checks a saved file completely before it opens it, and opens nothing if something is wrong. Use another copy of the file.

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

**"My Excel file is missing rows"**
They are probably hidden. Click the small **2** at the top left of the sheet to show them, or choose **All fields** on the Export screen.
