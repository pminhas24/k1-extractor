# K-1 Extractor 1.0

Reads Schedule K-1 (Form 1065) PDFs on your own computer and puts the values in Excel. It works offline.

**Check every value against the PDF before you use it.** The tool saves typing. It does not replace your review.

## What it does

- Reads the partnership and partner details, Boxes 1 to 20, the partner's liabilities (Item K1) and the capital account (Item L).
- Reads several PDFs at once, and PDFs that hold several partners' K-1s.
- Shows each K-1 for review, with each warning beside its field, and lets you correct values.
- Exports to Excel: one sheet, a tab for each K-1, or a file for each PDF.

## New in 1.0

- **No client files left behind.** Each PDF's temporary copy is deleted as soon as it has been read, also when reading fails. If the app was cut short, the next start deletes what was left.
- **Closed to other websites.** The app answers only its own page on this computer.
- **An attachment doesn't become a partner.** Statements, instructions and cover letters stay with their K-1, and a warning names their pages.
- **No silent blanks.** A number near the boxes that the tool can't place gives a warning with the number and where it is. "See Stmt 24" is never read as 24.
- **Scans say so:** "This looks like a scan. Enter it by hand."
- The version is shown at the top right.

## Limits

**What it can't read**

- **Scans and photos.** The tool reads text, not pictures. If a scan has text added by software (OCR), it reads that text, but the digits may be wrong. It warns you when it can tell that the text was added to a scan, but it can't always tell.
- **Attachments and statements.** Only the K-1 form itself is read. If a box says "STMT", look up the amount and enter it by hand.
- **Box 21, Item J (profit, loss and capital percentages), Item M and Item N** are not in the export. An amount in Box 21 or Item N gives a warning. Item J gives none.
- **Other K-1s:** Form 1120-S, Form 1041, Form 8865 and state K-1s are not supported.
- **A K-1 laid out very differently from the IRS form** may not be recognised. Then nothing is read and a warning says so.

**What can still go wrong**

- **It was tested only on synthetic K-1s**, never on a real client's: the 2025 IRS form filled in with made-up values, and simple made-up pages for other layouts. Output from real tax software has not been tested. Start with a few K-1s you have already entered by hand and compare every box.
- **A wrong value without a warning is still possible.** "No warnings" means the tool noticed nothing, not that the K-1 is right.
- **The tax year** is the first year printed on the form page. A date printed above the form's title could be taken for it. Check it. It can't be corrected in the app, and stays empty for a scan: change it in Excel.
- **Small whole amounts (1 to 23)** look like box numbers and may be left blank with a warning.
- **Letter-code boxes** (11, 13 to 15, 17 to 20): if one code has no amount, or one amount has no code, the whole box is left blank with a warning, because the amounts may be printed a line off.
- **Some numbers get no warning:** text at the very bottom of the page, below the form, and a number that looks like a year (2010 to 2039) after a word outside the boxes.
- **Liabilities:** if a Beginning amount is printed too, the Ending amount is left blank with a warning.

**Other**

- It recognises the names of some tax programs (Drake, UltraTax, ProConnect, Lacerte, GoSystem) when they are printed on the K-1. It uses this only as a label. It does not export to ProConnect or Lacerte, or to any other tax software. The only output is Excel.
- Corrections are kept only while the app is open.
- Deleted files are not securely erased. Use a computer with disk encryption (BitLocker or FileVault).
- Versions before 1.0 left copies of PDFs in the temp folder. This version can't tell them from other programs' files, so clear them once by hand. See [SECURITY.md](v1/SECURITY.md), section 5.
- `K1Extractor.exe` is not signed, so Windows shows a warning the first time.
