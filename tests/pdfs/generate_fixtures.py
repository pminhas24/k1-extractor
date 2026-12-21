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
    for name, data in fixtures.items():
        with open(os.path.join(out_dir, name), "wb") as f:
            f.write(data)
    return sorted(fixtures)


if __name__ == "__main__":
    for name in generate_all():
        print(f"wrote {name}")
