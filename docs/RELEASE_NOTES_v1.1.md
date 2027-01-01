# K-1 Extractor 1.1

Reads Schedule K-1 (Form 1065) PDFs on your own computer and puts the values in Excel. It works offline.

**Check every value against the PDF before you use it.** The tool saves typing. It does not replace your review.

## New in 1.1

- **The PDF beside the values.** Choose a value and the page shows where it was read. If the place isn't known exactly, nothing is marked. You can zoom and open the attachment pages.
- **Faster review.** Tick K-1s as reviewed, undo corrections, see what was read before you changed it, search, sort, and use the keyboard.
- **More of the form:** Item J, both columns of Item K1, Item N and Box 21. The tax year can be corrected, and a date above the form's title is no longer taken for it.
- **More checks,** as warnings only: Box 4c against 4a and 4b, Box 6b against 6a, the same K-1 twice, one ID number with two names, and mixed tax years.
- **Save my work** and **Open saved work.**
- **Compare with last year,** from a saved-work file, also as a tab in Excel.
- **More ways out:** a Totals tab, a CSV file, and review sheets to print.
- **A K-1 of Form 1120-S or Form 1041 is named** and not read.

## Limits

**What it can't read**

- **Scans and photos.** The tool reads text, not pictures. If a scan has text added by software (OCR), it reads that text, but the digits may be wrong. It can't always tell that a PDF is such a scan.
- **Attachments and statements.** Only the K-1 form itself is read. If a box says "STMT", look up the amount and enter it by hand. You can open the pages beside the values.
- **Other K-1s:** Form 1120-S, Form 1041, Form 8865 and state K-1s. Forms 1120-S and 1041 are recognised by their title only, and that was not tested on the real forms.
- **Items on the left half that aren't listed above,** such as Items D, H, I2, K2 and K3, are not read.
- **The Final K-1 and Amended K-1 boxes, and Item M (contributed property).** The tool doesn't read these checkboxes and gives no warning about them. Look at the PDF.
- **A K-1 laid out very differently from the IRS form** may not be recognised. Then nothing is read and a warning says so.

**What can still go wrong**

- **It was tested only on synthetic K-1s**, never on a real client's: the 2025 IRS form filled in with made-up values, and simple made-up pages for other layouts. Output from real tax software has not been tested. Start with a few K-1s you have already entered by hand and compare every box.
- **A wrong value without a warning is still possible.** "No warnings" means the tool noticed nothing, not that the K-1 is right.
- **The mark on the page** shows where the tool read a value. It doesn't say the value is right.
- **Values printed a whole row too high or too low** in Items J, K1, L and N can be read into the next row. If that leaves a number beside the table, a warning names it, but the other values may still be in the wrong row. Values halfway between two rows are left blank.
- **Small whole amounts (1 to 23)** look like box numbers and may be left blank with a warning.
- **Letter-code boxes** (11, 13 to 15, 17 to 20): if one code has no amount, or one amount has no code, the whole box is left blank with a warning.
- **Some numbers get no warning:** text at the very bottom of the page, below the form, and a number that looks like a year (2010 to 2039) after a word outside the boxes.
- **Totals** add what was read or typed. They leave out blank and unclear values and say how many.
- **Compare** matches K-1s by partnership EIN and partner SSN or TIN. If either is missing, or there is more than one candidate, the K-1 is listed as not matched.

**Saved work**

- **The file holds client data and is not encrypted.** Keep it where you keep the K-1s themselves.
- It has the values, corrections, warnings and reviewed marks. It does not have the PDFs, so the pages can't be shown after you open it.
- Nothing is saved by itself. What you don't save or export is gone when the app closes.

**Other**

- Page pictures are kept in memory only, up to 200 MB. In a very large batch some attachment pages may not be shown, and the app says so. 100 one-page K-1s need about 9 MB.
- The CSV and the printed sheets can't hide fields, so they hold only the fields that show.
- It does not export to ProConnect or Lacerte, or to any other tax software. The CSV is a plain table, not an import file for a tax program.
- Deleted files are not securely erased. Use a computer with disk encryption (BitLocker or FileVault).
- `K1Extractor.exe` is not signed, so Windows shows a warning the first time.
