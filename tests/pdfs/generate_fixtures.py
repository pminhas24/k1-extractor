"""Deterministic, stdlib-only generator for synthetic K-1 fixture PDFs.

Writes raw PDF 1.4 syntax with uncompressed text streams (sufficient for
pdfplumber). Re-running regenerates every fixture byte-for-byte.

ALL data is synthetic per GOAL.md hard constraint 3:
  - partner SSN/TINs start 000- (IRS never issues these)
  - partnership EINs start 00- (invalid IRS prefix)
  - names are obviously fictional ("Test Partner Alpha", "00 Example St")

Usage:  python tests/pdfs/generate_fixtures.py  (from repo root; writes into tests/pdfs/)
"""
import os
import re

PAGE_W, PAGE_H = 612, 792
FONT_SIZE = 10


def _esc(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _page_stream(lines) -> bytes:
    """lines: iterable of (x, top, text). top is distance from page top."""
    ops = []
    for x, top, text in lines:
        y = PAGE_H - top - FONT_SIZE  # convert top-based layout to PDF baseline y
        ops.append(f"BT /F1 {FONT_SIZE} Tf {x} {y} Td ({_esc(text)}) Tj ET")
    return ("\n".join(ops)).encode("latin-1")


def build_pdf(pages) -> bytes:
    """pages: list of line-lists (see _page_stream). Returns full PDF bytes."""
    objects = []  # list of bytes bodies; object number = index + 1

    n_pages = len(pages)
    font_obj_num = 3 + 2 * n_pages
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(n_pages))

    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")                       # 1
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode())  # 2

    for i, lines in enumerate(pages):
        stream = _page_stream(lines)
        page_num = 3 + 2 * i
        objects.append(
            (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] "
             f"/Resources << /Font << /F1 {font_obj_num} 0 R >> >> "
             f"/Contents {page_num + 1} 0 R >>").encode()
        )
        objects.append(
            f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"
        )

    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")  # font

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for num, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{num} 0 obj\n".encode() + body + b"\nendobj\n"

    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n").encode()
    return bytes(out)


def k1_page(partner, vendor_line=None):
    """Standard synthetic K-1 page layout for one partner.

    partner keys: partnership_name, partnership_ein, partner_ssn, partner_name,
    plus optional amount rows: box_1, box_5, box_9a, box_12, capital_beginning,
    capital_ending, and multi-code sections box_14 / box_20 as [(code, value), ...].

    Layout rules honoured (see extractor/field_extractor.py):
      - "right" fields: value on the SAME baseline, right of the label (Pass 2).
      - "below" fields: value line indented +10pt, within the label's span +-15pt.
      - rows are >=20pt apart so no value bleeds into an adjacent box's window.
    """
    lines = [
        (36, 30, "Schedule K-1 (Form 1065) 2024"),
        (300, 30, "Final K-1"),
        (36, 60, "B Partnership's name, address, city, state, and ZIP code"),
        (46, 80, partner["partnership_name"]),
        (46, 95, "00 Example St, Faketown, ZZ 00000"),
        (36, 115, f"A Partnership's employer identification number {partner['partnership_ein']}"),
        (36, 140, "E Partner's SSN or TIN"),
        (46, 160, partner["partner_ssn"]),
        (36, 180, "F Name, address, city, state, and ZIP code"),
        (46, 200, partner["partner_name"]),
        (46, 215, "00 Sample Ave, Faketown, ZZ 00000"),
        (36, 235, f"H General partner or LLC {partner.get('partner_type', 'General partner')}"),
        (36, 255, f"I1 What type of entity is this partner {partner.get('entity_type', 'Domestic LLC')}"),
    ]
    y = 280
    amount_rows = [
        ("box_1", "Ordinary business income (loss)"),
        ("box_5", "Interest income"),
        ("box_9a", "Net long-term capital gain (loss)"),
        ("box_12", "Section 179 deduction"),
        ("capital_beginning", "Beginning capital account"),
        ("capital_ending", "Ending capital account"),
    ]
    for key, label in amount_rows:
        if key in partner:
            lines.append((36, y, f"{label} {partner[key]}"))
            y += 20
    multi_code_rows = [
        ("box_11", "Other income (loss)"),
        ("box_13", "Other deductions"),
        ("box_14", "Self-employment earnings (loss)"),
        ("box_15", "Credits"),
        ("box_17", "Alternative minimum tax (AMT) items"),
        ("box_18", "Tax-exempt income and nondeductible expenses"),
        ("box_19", "Distributions"),
        ("box_20", "Other information"),
    ]
    for key, label in multi_code_rows:
        if key in partner:
            lines.append((36, y, label))
            y += 20
            for code, value in partner[key]:
                lines.append((46, y, f"{code} {value}"))
                y += 20
    if vendor_line:
        lines.append((36, 750, vendor_line))
    return lines


MULTI_PARTNER = [
    {
        "partnership_name": "Test Partnership Alpha LLC",
        "partnership_ein": "00-1111111",
        "partner_ssn": "000-11-2345",
        "partner_name": "Test Partner Alpha",
        "box_1": "11,111",
        "partner_type": "General partner",
        "entity_type": "Domestic LLC",
    },
    {
        "partnership_name": "Test Partnership Alpha LLC",
        "partnership_ein": "00-1111111",
        "partner_ssn": "000-22-3456",
        "partner_name": "Test Partner Bravo",
        "box_1": "22,222",
        "partner_type": "Limited partner or other LLC member",
        "entity_type": "Single-member LLC",
    },
    {
        "partnership_name": "Test Partnership Alpha LLC",
        "partnership_ein": "00-1111111",
        "partner_ssn": "000-33-4567",
        "partner_name": "Test Partner Charlie",
        "box_1": "33,333",
        "partner_type": "General partner",
        "entity_type": "Individual",
    },
]


def _single_partner(slug, ssn, ein, box1, box20, capital_ending,
                     partner_type="General partner", entity_type="Domestic LLC"):
    title = slug.capitalize()
    return {
        "partnership_name": f"Test Partnership {title} LLC",
        "partnership_ein": ein,
        "partner_ssn": ssn,
        "partner_name": f"Test Partner {title}",
        "box_1": box1,
        "capital_ending": capital_ending,
        "box_20": box20,
        "partner_type": partner_type,
        "entity_type": entity_type,
    }


# One fixture per vendor fingerprint (extractor/fingerprint.py) plus a generic
# fixture with no vendor string at all.
SINGLE_PARTNERS = {
    "drake.pdf": (
        _single_partner("drake", "000-44-0001", "00-2222201", "1,100",
                        [("Z", "12,000"), ("AH", "3,500")], "51,000",
                        partner_type="Limited liability company member-manager",
                        entity_type="Single-member LLC"),
        "Drake Software 2024",
    ),
    "ultratax.pdf": (
        _single_partner("ultratax", "000-44-0002", "00-2222202", "2,100",
                        [("A", "800"), ("Z", "14,000")], "52,000"),
        "UltraTax CS",
    ),
    "proconnect.pdf": (
        _single_partner("proconnect", "000-44-0003", "00-2222203", "3,100",
                        [("Z", "16,000")], "53,000"),
        "Intuit ProConnect Tax",
    ),
    "lacerte.pdf": (
        _single_partner("lacerte", "000-44-0004", "00-2222204", "4,100",
                        [("B", "900"), ("AH", "2,700")], "54,000"),
        "Intuit Lacerte Tax",
    ),
    "gosystem.pdf": (
        _single_partner("gosystem", "000-44-0005", "00-2222205", "5,100",
                        [("Z", "18,000")], "55,000"),
        "Thomson Reuters GoSystem Tax RS",
    ),
    "generic.pdf": (
        _single_partner("generic", "000-44-0006", "00-2222206", "6,100",
                        [("AH", "4,400")], "56,000"),
        None,
    ),
}


# GOAL item (e): a fixture exercising two multi-code boxes at once (box_14 and
# box_18), adjacent on the page, to prove sections are bounded and don't bleed.
MULTI_CODE_PARTNER = {
    "partnership_name": "Test Partnership Delta LLC",
    "partnership_ein": "00-2222299",
    "partner_ssn": "000-44-0099",
    "partner_name": "Test Partner Delta",
    "box_1": "7,700",
    "capital_ending": "57,000",
    "box_14": [("A", "5,500")],
    "box_18": [("B", "1,200"), ("C", "800")],
}


# ---------------------------------------------------------------------------
# 2025 IRS layout: Item G is answered with two checkboxes, not free text.
# Kept fully separate from build_pdf/k1_page above so every pre-existing fixture
# regenerates byte-for-byte (GOAL.md hard constraint 5).
# ---------------------------------------------------------------------------

ITEM_G_TOP = 235
ITEM_G_BOX_SIZE = 8
ITEM_G_GENERAL_BOX_X = 57.6
ITEM_G_LIMITED_BOX_X = 180.0


def _item_g_box_pdf_y():
    # Box sits on the Item G text row (rows are top-based; PDF y is bottom-based).
    return PAGE_H - ITEM_G_TOP - FONT_SIZE - 1


def k1_page_2025_item_g(partner):
    """Synthetic 2025-layout K-1 page: Item G checkbox row instead of Item H text."""
    return [
        (36, 30, "Schedule K-1 (Form 1065) 2025"),
        (300, 30, "Final K-1"),
        (36, 60, "B Partnership's name, address, city, state, and ZIP code"),
        (46, 80, partner["partnership_name"]),
        (46, 95, "00 Example St, Faketown, ZZ 00000"),
        (36, 115, f"A Partnership's employer identification number {partner['partnership_ein']}"),
        (36, 140, "E Partner's SSN or TIN"),
        (46, 160, partner["partner_ssn"]),
        (36, 180, "F Name, address, city, state, and ZIP code"),
        (46, 200, partner["partner_name"]),
        (46, 215, "00 Sample Ave, Faketown, ZZ 00000"),
        (36, ITEM_G_TOP, "G"),
        (72, ITEM_G_TOP, "General partner or LLC"),
        (194, ITEM_G_TOP, "Limited partner or other LLC"),
        (72, ITEM_G_TOP + 12, "member-manager"),
        (194, ITEM_G_TOP + 12, "member"),
        (36, 275, f"I1 What type of entity is this partner {partner.get('entity_type', 'Domestic LLC')}"),
        (36, 300, f"Ordinary business income (loss) {partner['box_1']}"),
        (36, 750, "TEST DATA - NOT FOR FILING"),
    ]


def build_pdf_2025_item_g(lines, x_mark_box_x=None, widget_states=None):
    """One-page PDF with the Item G boxes drawn as stroked squares.

    x_mark_box_x:  draw an "X" glyph inside the box at this x (tax-software style).
    widget_states: optional (general_state, limited_state) such as ("Off", "On"),
                   adding checkbox form-field widgets over the boxes (fillable style).
    """
    y = _item_g_box_pdf_y()
    ops = [_page_stream(lines).decode("latin-1")]
    for bx in (ITEM_G_GENERAL_BOX_X, ITEM_G_LIMITED_BOX_X):
        ops.append(f"0 G 0.5 w {bx} {y} {ITEM_G_BOX_SIZE} {ITEM_G_BOX_SIZE} re S")
    if x_mark_box_x is not None:
        ops.append(f"BT /F1 8 Tf {x_mark_box_x + 1.5} {y + 1.5} Td (X) Tj ET")
    stream = ("\n".join(ops)).encode("latin-1")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",                              # 1
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",                      # 2
    ]
    annots = ""
    widget_objs = []
    if widget_states:
        nums = []
        for i, (bx, state) in enumerate(zip(
                (ITEM_G_GENERAL_BOX_X, ITEM_G_LIMITED_BOX_X), widget_states)):
            num = 6 + i
            nums.append(f"{num} 0 R")
            widget_objs.append(
                (f"<< /Type /Annot /Subtype /Widget /FT /Btn /T (c1_4[{i}]) "
                 f"/Rect [{bx} {y} {bx + ITEM_G_BOX_SIZE} {y + ITEM_G_BOX_SIZE}] "
                 f"/AS /{state} /F 4 /P 3 0 R >>").encode()
            )
        annots = f" /Annots [{' '.join(nums)}]"
    objects.append(
        (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] "
         f"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R{annots} >>").encode()
    )                                                                      # 3
    objects.append(
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream"
    )                                                                      # 4
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")  # 5
    objects.extend(widget_objs)                                            # 6, 7

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for num, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{num} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n").encode()
    return bytes(out)


ITEM_G_PARTNERS = {
    "item_g_2025_general_x.pdf": {
        "partnership_name": "Test Partnership Golf LLC",
        "partnership_ein": "00-3333301",
        "partner_ssn": "000-55-0001",
        "partner_name": "Test Partner Golf",
        "box_1": "8,100",
    },
    "item_g_2025_limited_widget.pdf": {
        "partnership_name": "Test Partnership Hotel LLC",
        "partnership_ein": "00-3333302",
        "partner_ssn": "000-55-0002",
        "partner_name": "Test Partner Hotel",
        "box_1": "8,200",
    },
}


# ---------------------------------------------------------------------------
# The real 2025 IRS Schedule K-1 (Form 1065), "flattened": values printed into
# the form's own field boxes the way a PDF viewer prints filled form fields,
# with the fields removed. Built as an incremental update on top of the
# committed IRS form in test_k1_partner3.pdf (that file is only read, never
# changed): the update keeps the form's own page content, drops the earlier
# test overlay, the fields and the AcroForm, and adds one uncompressed content
# stream with the values. Still stdlib only and byte-for-byte deterministic.
# ---------------------------------------------------------------------------

IRS_2025_FORM = "test_k1_partner3.pdf"
FORM_H = 792

# Field boxes on the 2025 form, as (x0, x1, top, bottom) in top-based points,
# read from the form's own field widgets. Amount boxes are right-aligned, code
# boxes centred, like the form fields they come from.
_P3_LEFT = (331.2, 445.6)
_P3_CODE_L = (309.6, 331.2)
_P3_CODE_R = (446.4, 468.0)
_P3_AMT_R = (468.0, 574.0)
_CAP = (194.4, 302.4)
FORM_2025_AMOUNT_BOXES = {
    "box_1": (82, 96), "box_2": (106, 120), "box_3": (129.9, 144),
    "box_4a": (154, 168), "box_4b": (178, 192), "box_4c": (202, 216),
    "box_5": (226, 240), "box_6a": (250, 264), "box_6b": (274, 288),
    "box_6c": (298, 312), "box_7": (322, 336), "box_8": (346, 360),
    "box_9a": (370, 384), "box_9b": (394, 408), "box_9c": (418, 432),
    "box_10": (442, 456), "box_12": (514, 528), "box_21": (514, 528),
}
# Items on the left half: Item J, Item K1 and Item N, as (x0, x1, top, bottom).
FORM_2025_LEFT_BOXES = {
    **{f"item_j_{row}_{column}": (x0, x1, top, top + 12)
       for row, top in (("profit", 444), ("loss", 456), ("capital", 468))
       for column, x0, x1 in (("beginning", 79.2, 180), ("ending", 194.4, 288))},
    **{f"liability_{row}{column}": (x0, x1, top, top + 12)
       for row, top in (("nonrecourse", 528), ("qualified_nonrecourse", 552), ("recourse", 564))
       for column, x0, x1 in (("_beginning", 144, 215.2), ("", 230.4, 302.4))},
    "item_n_beginning": (194.4, 302.4, 732, 744), "item_n_ending": (194.4, 302.4, 744, 756),
}
# Checkboxes: "final_k1": True ticks the box, "item_m": "yes" or "no" ticks one of two.
FORM_2025_CHECKBOXES = {
    "final_k1": (324, 46), "amended_k1": (403.2, 46), "item_m_yes": (57.6, 718), "item_m_no": (100.8, 718)}
# Multi-code boxes: one (top, bottom) per code line, in the form's left or right column.
FORM_2025_CODE_LINES = {
    "box_11": ("left", [(466, 480), (480, 504)]),
    "box_13": ("left", [(538, 552), (552, 576)]),
    "box_14": ("right", [(82, 96), (96, 120)]),
    "box_15": ("right", [(130, 144), (144, 168)]),
    "box_17": ("right", [(202, 216), (216, 240), (240, 264)]),
    "box_18": ("right", [(288, 300), (300, 324), (324, 348)]),
    "box_19": ("right", [(358, 372), (372, 396)]),
    "box_20": ("right", [(406, 432), (432, 456), (456, 480), (480, 504)]),
}
FORM_2025_CAPITAL_ROWS = {
    "capital_beginning": (624, 636), "capital_contributions": (636, 648),
    "capital_net_income": (648, 660), "capital_other": (660, 672),
    "capital_withdrawals": (672, 684), "capital_ending": (684, 696),
}
FORM_2025_ITEM_G_BOXES = {"general": (57.6, 65.6, 338, 346), "limited": (180, 188, 338, 346)}

# Helvetica advance widths (per 1000 em) for the characters values use.
_HELV_W = dict.fromkeys("0123456789$", 556)
_HELV_W.update({",": 278, ".": 278, " ": 278, "(": 333, ")": 333, "-": 333})
_HELV_W.update(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                   [667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833,
                    722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]))


def _helv_width(text, size):
    return sum(_HELV_W.get(c, 556) for c in text) * size / 1000.0


def _baseline_for(top, bottom, size):
    # Centre the glyph box vertically in the field, as viewers do for
    # single-line fields (glyph box runs ~0.79 em above to ~0.21 em below baseline).
    return (top + bottom) / 2 + 0.29 * size


def _text_op(font, size, x, baseline_top, text):
    return (f"BT /{font} {size:g} Tf 0 g {x:.2f} {FORM_H - baseline_top:.2f} Td "
            f"({_esc(text)}) Tj ET")


def form_2025_ops(values):
    """Content-stream operators that print `values` into the 2025 form's boxes.

    values keys: any FORM_2025_AMOUNT_BOXES / FORM_2025_CAPITAL_ROWS key -> str;
    any FORM_2025_CODE_LINES key -> [(code, amount), ...];
    "item_g" -> "general" | "limited" | None;
    "text" -> [(x, pdf_baseline_y, size, text), ...] for name/address/ID lines.
    """
    size = 10
    ops = []
    for key, (top, bottom) in FORM_2025_AMOUNT_BOXES.items():
        if key in values:
            text = values[key]
            x = (_P3_AMT_R if key == "box_21" else _P3_LEFT)[1] - 2 - _helv_width(text, size)
            ops.append(_text_op("helv", size, x, _baseline_for(top, bottom, size), text))
    for key, (column, lines) in FORM_2025_CODE_LINES.items():
        code_box, amt_box = (_P3_CODE_L, _P3_LEFT) if column == "left" else (_P3_CODE_R, _P3_AMT_R)
        for (code, amount), (top, bottom) in zip(values.get(key, []), lines):
            base = _baseline_for(top, bottom, size)
            if code:
                cx = (code_box[0] + code_box[1]) / 2 - _helv_width(code, size) / 2
                ops.append(_text_op("helv", size, cx, base, code))
            ax = amt_box[1] - 2 - _helv_width(amount, size)
            ops.append(_text_op("helv", size, ax, base, amount))
    for key, (top, bottom) in FORM_2025_CAPITAL_ROWS.items():
        if key in values:
            text = values[key]
            x = _CAP[1] - 2 - _helv_width(text, size)
            ops.append(_text_op("helv", size, x, _baseline_for(top, bottom, size), text))
    for key, (x0, x1, top, bottom) in FORM_2025_LEFT_BOXES.items():
        if key in values:
            text = values[key]
            ops.append(_text_op("helv", size, x1 - 2 - _helv_width(text, size), _baseline_for(top, bottom, size), text))
    for key, (x0, bottom) in FORM_2025_CHECKBOXES.items():
        if values.get(key) or key == f"item_m_{values.get('item_m')}":
            ops.append(f"BT /ZaDb 7 Tf 0 g {x0 + 1:.2f} {FORM_H - bottom + 1.5:.2f} Td (4) Tj ET")
    if values.get("item_g"):
        x0, x1, top, bottom = FORM_2025_ITEM_G_BOXES[values["item_g"]]
        # ZapfDingbats "4" is the check mark viewers print in a ticked box.
        ops.append(f"BT /ZaDb 7 Tf 0 g {x0 + 1:.2f} {FORM_H - bottom + 1.5:.2f} Td (4) Tj ET")
    for x, y, tsize, text in values.get("text", []):
        ops.append(f"BT /helv {tsize:g} Tf 0 g {x:g} {y:g} Td ({_esc(text)}) Tj ET")
    return "\n".join(ops)


def _obj_body(data, num):
    m = re.search(rb"(?:^|[\r\n])%d 0 obj\s*(.*?)endobj" % num, data, re.S)
    assert m, f"object {num} not found"
    return m.group(1).strip()


def build_flattened_2025_form(form_bytes, values):
    """Incremental update on the IRS form: values printed in, fields removed."""
    trailer = form_bytes[form_bytes.rindex(b"trailer"):]
    size = int(re.search(rb"/Size (\d+)", trailer).group(1))
    root = int(re.search(rb"/Root (\d+) 0 R", trailer).group(1))
    info = re.search(rb"/Info (\d+) 0 R", trailer).group(1).decode()
    ids = re.search(rb"/ID\s*\[(.*?)\]", trailer).group(1).decode()
    prev = int(re.search(rb"startxref\s+(\d+)", form_bytes[-64:]).group(1))

    catalog = _obj_body(form_bytes, root)
    pages_num = int(re.search(rb"/Pages (\d+) 0 R", catalog).group(1))
    page_num = int(re.search(rb"/Kids\s*\[(\d+) 0 R\]", _obj_body(form_bytes, pages_num)).group(1))
    page = _obj_body(form_bytes, page_num)

    # Keep the form's own drawing (the q ... Q wrapped streams); drop the old
    # test overlay that followed it, and every form field.
    contents = re.search(rb"/Contents\s*\[([^\]]*)\]", page).group(1).split(b" R")
    refs = [c.strip() + b" R" for c in contents if c.strip()]
    q_end = next(i for i, r in enumerate(refs)
                 if _stream_text(form_bytes, int(r.split()[0])) == b"Q")
    content_num, zadb_num = size, size + 1
    new_contents = b" ".join(refs[:q_end + 1] + [b"%d 0 R" % content_num])
    new_page = re.sub(rb"/Contents\s*\[[^\]]*\]", b"/Contents[" + new_contents + b"]", page)
    new_page = re.sub(rb"/Annots \d+ 0 R", b"", new_page)
    new_page = new_page.replace(b"/Font<<", b"/Font<</ZaDb %d 0 R" % zadb_num, 1)
    new_catalog = re.sub(rb"/AcroForm \d+ 0 R|/Perms \d+ 0 R", b"", catalog)

    stream = form_2025_ops(values).encode("latin-1")
    new_objects = {
        root: new_catalog,
        page_num: new_page,
        content_num: b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        zadb_num: b"<< /Type /Font /Subtype /Type1 /BaseFont /ZapfDingbats >>",
    }
    out = bytearray(form_bytes if form_bytes.endswith(b"\n") else form_bytes + b"\n")
    offsets = {}
    for num in sorted(new_objects):
        offsets[num] = len(out)
        out += b"%d 0 obj\n" % num + new_objects[num] + b"\nendobj\n"
    xref_pos = len(out)
    out += b"xref\n"
    for num in sorted(offsets):
        out += b"%d 1\n%010d 00000 n \n" % (num, offsets[num])
    out += (f"trailer\n<< /Size {size + 2} /Root {root} 0 R /Info {info} 0 R "
            f"/ID [{ids}] /Prev {prev} >>\nstartxref\n{xref_pos}\n%%EOF\n").encode()
    return bytes(out)


def _stream_text(data, num):
    body = _obj_body(data, num)
    if b"stream" not in body or b"/Filter" in body.split(b"stream")[0]:
        return None
    return body.split(b"stream", 1)[1].rsplit(b"endstream", 1)[0].strip()


# ---------------------------------------------------------------------------
# The same 2025 form filled in but NOT flattened: the values live only in the
# form fields (/V), as when a fillable PDF is typed into and saved.
# ---------------------------------------------------------------------------

# Form field name(s) behind each item, as (name) or [(code name, amount name), ...].
FORM_2025_FIELDS = {
    "partnership_ein": "f1_6[0]", "partnership_name": "f1_7[0]",
    "partner_ein": "f1_9[0]", "partner_name": "f1_10[0]", "entity_type": "f1_13[0]",
    "year_end": "f1_5[0]", "item_j_beginning": "f1_14[0]", "item_j_ending": "f1_15[0]",
    "liability_nonrecourse_beginning": "f1_20[0]", "liability_nonrecourse": "f1_21[0]",
    "liability_qualified_nonrecourse_beginning": "f1_22[0]", "liability_qualified_nonrecourse": "f1_23[0]",
    "liability_recourse_beginning": "f1_24[0]", "liability_recourse": "f1_25[0]",
    "item_j_loss_beginning": "f1_16[0]", "item_j_loss_ending": "f1_17[0]",
    "item_j_capital_beginning": "f1_18[0]", "item_j_capital_ending": "f1_19[0]",
    "item_n_beginning": "f1_32[0]", "item_n_ending": "f1_33[0]",
    "capital_beginning": "f1_26[0]", "capital_contributions": "f1_27[0]",
    "capital_net_income": "f1_28[0]", "capital_other": "f1_29[0]",
    "capital_withdrawals": "f1_30[0]", "capital_ending": "f1_31[0]",
    "box_1": "f1_34[0]", "box_2": "f1_35[0]", "box_3": "f1_36[0]", "box_4a": "f1_37[0]",
    "box_4b": "f1_38[0]", "box_4c": "f1_39[0]", "box_5": "f1_40[0]", "box_6a": "f1_41[0]",
    "box_6b": "f1_42[0]", "box_6c": "f1_43[0]", "box_7": "f1_44[0]", "box_8": "f1_45[0]",
    "box_9a": "f1_46[0]", "box_9b": "f1_47[0]", "box_9c": "f1_48[0]", "box_10": "f1_49[0]",
    "box_12": "f1_54[0]", "box_21": "f1_66[0]",
    "box_11": [("f1_50[0]", "f1_51[0]"), ("f1_52[0]", "f1_53[0]")],
    "box_13": [("Line13[0]", "f1_55[0]"), ("f1_56[0]", "f1_57[0]")],
    "box_14": [("Line14[0]", "f1_60[0]"), ("f1_61[0]", "f1_62[0]")],
    "box_15": [("Line15[0]", "f1_63[0]"), ("f1_64[0]", "f1_65[0]")],
    "box_17": [("Line17[0]", "f1_79[0]"), ("f1_80[0]", "f1_81[0]")],
    "box_18": [("Line18[0]", "f1_84[0]"), ("f1_85[0]", "f1_86[0]")],
    "box_19": [("Line19[0]", "f1_89[0]"), ("f1_90[0]", "f1_91[0]")],
    "box_20": [("Line20[0]", "f1_92[0]"), ("f1_93[0]", "f1_94[0]"),
               ("f1_95[0]", "f1_96[0]"), ("f1_97[0]", "f1_98[0]")],
}


def _pdf_text(text):
    return b"<FEFF" + text.encode("utf-16-be").hex().upper().encode() + b">"


def build_fillable_2025_form(form_bytes, values, printed=None, widget_extra=b""):
    """The IRS form with `values` (FORM_2025_FIELDS keys) typed into its fields.

    printed: optional form_2025_ops values that are also printed on the page.
    widget_extra: raw PDF entries added to every filled field."""
    by_name = {}
    for key, value in values.items():
        names = FORM_2025_FIELDS[key]
        if isinstance(names, str):
            by_name[names] = value
        else:
            for (code_name, amount_name), (code, amount) in zip(names, value):
                by_name[code_name], by_name[amount_name] = code, amount

    base = build_flattened_2025_form(form_bytes, printed or {})
    trailer = base[base.rindex(b"trailer"):]
    root = int(re.search(rb"/Root (\d+) 0 R", trailer).group(1))
    prev = int(re.search(rb"startxref\s+(\d+)", trailer).group(1))
    catalog = _obj_body(form_bytes, root)
    pages_num = int(re.search(rb"/Pages (\d+) 0 R", catalog).group(1))
    page_num = int(re.search(rb"/Kids\s*\[(\d+) 0 R\]", _obj_body(form_bytes, pages_num)).group(1))
    annots = re.search(rb"/Annots \d+ 0 R", _obj_body(form_bytes, page_num)).group(0)
    start = base.rindex(b"\n%d 0 obj\n" % page_num)      # the updated page object
    page = base[start:base.index(b"endobj", start)].split(b"obj\n", 1)[1].strip()

    new_objects = {root: catalog, page_num: page[:-2] + annots + b">>"}
    for m in re.finditer(rb"(\d+) 0 obj\s*(<</Type/Annot/Subtype/Widget.*?>>)\s*endobj",
                         form_bytes, re.S):
        name = bytes.fromhex(re.search(rb"/T<FEFF([0-9A-F]+)>", m.group(2)).group(1).decode())
        value = by_name.pop(name.decode("utf-16-be"), "")
        if value:
            new_objects[int(m.group(1))] = (
                m.group(2)[:-2] + b"/V" + _pdf_text(value) + widget_extra + b">>")
    assert not by_name, f"no such form fields: {sorted(by_name)}"

    out = bytearray(base)
    offsets = {}
    for num in sorted(new_objects):
        offsets[num] = len(out)
        out += b"%d 0 obj\n" % num + new_objects[num] + b"\nendobj\n"
    xref_pos = len(out)
    out += b"xref\n" + b"".join(b"%d 1\n%010d 00000 n \n" % (n, offsets[n]) for n in sorted(offsets))
    out += re.sub(rb"/Prev \d+", b"/Prev %d" % prev, trailer[:trailer.index(b"startxref")])
    out += b"startxref\n%d\n%%%%EOF\n" % xref_pos
    return bytes(out)


# Synthetic demo K-1 on the 2025 IRS form. Every value sits in its own box.
# Box 1 and Box 14 code A share 31,950 on purpose (both must be kept), and the
# capital account adds up: 20,000 + 5,000 + 31,950 + 0 - 7,500 = 49,450.
K1_2025_DEMO = {
    "item_g": "general",
    "box_1": "31,950",
    "box_2": "2,500",
    "box_5": "250",
    "box_14": [("A", "31,950")],
    "box_19": [("A", "7,500")],
    "box_20": [("Z", "12,000")],
    "capital_beginning": "20,000",
    "capital_contributions": "5,000",
    "capital_net_income": "31,950",
    "capital_other": "0",
    "capital_withdrawals": "7,500",
    "capital_ending": "49,450",
    "text": [
        (250, 625, 8, "00-2025001"),
        (70, 587, 8, "Test Partnership Demo LLC"),
        (70, 574, 8, "00 Example St, Faketown, ZZ 00000"),
        (70, 506, 8, "000-55-2025"),
        (70, 475, 8, "Test Partner Demo"),
        (70, 460, 8, "00 Sample Ave, Faketown, ZZ 00000"),
        (185, 386, 8, "Individual"),
        (355, 82, 10, "TEST DATA - NOT FOR FILING"),
    ],
}


def build_k1_2025_demo(form_dir=None):
    form_dir = form_dir or os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(form_dir, IRS_2025_FORM), "rb") as f:
        return build_flattened_2025_form(f.read(), K1_2025_DEMO)


def generate_all(out_dir=None):
    out_dir = out_dir or os.path.dirname(os.path.abspath(__file__))
    fixtures = {
        "multi_partner.pdf": build_pdf([k1_page(p) for p in MULTI_PARTNER]),
        "multi_code_boxes.pdf": build_pdf([k1_page(MULTI_CODE_PARTNER)]),
    }
    for name, (partner, vendor_line) in SINGLE_PARTNERS.items():
        fixtures[name] = build_pdf([k1_page(partner, vendor_line=vendor_line)])
    fixtures["item_g_2025_general_x.pdf"] = build_pdf_2025_item_g(
        k1_page_2025_item_g(ITEM_G_PARTNERS["item_g_2025_general_x.pdf"]),
        x_mark_box_x=ITEM_G_GENERAL_BOX_X,
    )
    fixtures["item_g_2025_limited_widget.pdf"] = build_pdf_2025_item_g(
        k1_page_2025_item_g(ITEM_G_PARTNERS["item_g_2025_limited_widget.pdf"]),
        widget_states=("Off", "On"),
    )
    fixtures["k1_2025_demo.pdf"] = build_k1_2025_demo()
    for name, data in fixtures.items():
        with open(os.path.join(out_dir, name), "wb") as f:
            f.write(data)
    return sorted(fixtures)


if __name__ == "__main__":
    for name in generate_all():
        print(f"wrote {name}")
