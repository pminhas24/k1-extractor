"""Attachments and statements must never become a partner, and never vanish."""
import glob
import os
import re

import pdfplumber
import pytest

from extractor.field_map import FIELD_MAP
from extractor.orchestrator import extract_all_k1s
from extractor.page_grouper import group_pages, is_k1_header_page
from form_labels import review_notes
from tests.pdfs.generate_fixtures import MULTI_PARTNER, build_pdf, k1_page

PDFS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pdfs")
ALPHA, BRAVO, CHARLIE = (k1_page(p) for p in MULTI_PARTNER)

STATEMENT = [
    (36, 30, "Schedule K-1 (Form 1065) 2024"),
    (36, 50, "Statement 1 - Box 20, Other information"),
    (36, 80, "Partnership's name: Test Partnership Alpha LLC"),
    (36, 95, "Partner's SSN or TIN: 000-11-2345"),
    (36, 130, "Ordinary business income (loss) 77,777"),
    (36, 150, "Z 88,888"),
]
CODES_PAGE = [
    (36, 30, "Schedule K-1 (Form 1065) 2018 Page 2"),
    (36, 50, "This list identifies the codes used on Schedule K-1 for all partners."),
    (36, 80, "1. Ordinary business income (loss). Determine whether the income is passive."),
    (36, 100, "2. Net rental real estate income (loss)"), (36, 120, "5. Interest income"),
    (36, 140, "20. Other information"),
]
INSTRUCTIONS = [
    (36, 30, "2024 Partner's Instructions for Schedule K-1 (Form 1065)"),
    (36, 50, "Department of the Treasury Internal Revenue Service"),
    (36, 80, "Box 1. Ordinary Business Income (Loss)"),
]
COVER_LETTER = [
    (36, 60, "January 5, 2026"), (36, 90, "Dear Partner,"),
    (36, 110, "Enclosed is your 2024 Schedule K-1 (Form 1065) from Test Partnership Alpha LLC."),
]
QBI = [(36, 30, "Section 199A Information"), (36, 50, "K-1 (Form 1065) attachment"),
       (36, 70, "Partner's share of QBI 66,666")]
OTHER_K1 = [(36, 30, "Schedule K-1 (Form 1120-S) 2024"), (36, 60, "A Corporation's employer identification number"),
            (36, 90, "D Shareholder's identifying number"), (36, 120, "Ordinary business income (loss) 55,555")]
ATTACHMENTS = {"statement": STATEMENT, "codes": CODES_PAGE, "instructions": INSTRUCTIONS,
               "cover letter": COVER_LETTER, "qbi": QBI, "1120-S": OTHER_K1}
# Copies the lettered items too: too much like the form to call either way.
LOOKALIKE = [
    (36, 30, "Schedule K-1 (Form 1065) 2024 Supplemental Information"),
    (36, 60, "A Partnership's employer identification number 00-1111111"),
    (36, 80, "B Partnership's name, address, city, state, and ZIP code"), (46, 100, "Test Partnership Alpha LLC"),
    (36, 120, "E Partner's SSN or TIN"), (46, 140, "000-11-2345"),
    (36, 160, "F Name, address, city, state, and ZIP code"), (46, 180, "Test Partner Alpha"),
    (36, 220, "Ordinary business income (loss) 77,777"),
]


def read(tmp_path, *pages):
    path = tmp_path / "k1.pdf"
    path.write_bytes(build_pdf(list(pages)))
    return extract_all_k1s(str(path))


def names(results):
    return [r.partner_name for r in results]


def messages(result):
    return [n["message"] for n in review_notes(result.warnings, result.fields)]


def pages_message(result):
    return [m for m in messages(result) if m.startswith(("Page ", "Pages "))]


@pytest.mark.parametrize("page", ATTACHMENTS.values(), ids=ATTACHMENTS)
class TestOneAttachment:
    def test_after_a_partner(self, tmp_path, page):
        [k1] = read(tmp_path, ALPHA, page)
        assert k1.partner_name == "Test Partner Alpha"
        assert k1.fields["box_1"].value == "11,111"
        assert "Page 2" in " ".join(pages_message(k1))

    def test_before_the_first_partner(self, tmp_path, page):
        results = read(tmp_path, page, ALPHA, BRAVO)
        assert names(results) == ["Test Partner Alpha", "Test Partner Bravo"]
        assert results[0].fields["box_1"].value == "11,111"
        assert "Page 1" in " ".join(pages_message(results[0]))
        assert pages_message(results[1]) == []
        assert [r.tax_year for r in results] == ["2024", "2024"]

    def test_between_partners(self, tmp_path, page):
        results = read(tmp_path, ALPHA, page, page, BRAVO)
        assert names(results) == ["Test Partner Alpha", "Test Partner Bravo"]
        assert [r.fields["box_1"].value for r in results] == ["11,111", "22,222"]
        assert "Pages 2 and 3" in " ".join(pages_message(results[0]))
        assert pages_message(results[1]) == []


def test_two_real_partners_in_a_row_have_no_page_warning(tmp_path):
    results = read(tmp_path, ALPHA, BRAVO, CHARLIE)
    assert names(results) == ["Test Partner Alpha", "Test Partner Bravo", "Test Partner Charlie"]
    assert [pages_message(r) for r in results] == [[], [], []]


def test_nothing_from_an_attachment_ends_up_in_a_box(tmp_path):
    """Box 20 is the last box, so its section used to run on into the next page."""
    partner = {**MULTI_PARTNER[0], "box_20": [("Z", "12,000")]}
    [k1] = read(tmp_path, k1_page(partner), STATEMENT)
    assert [(c.code, c.value) for c in k1.fields["box_20"]] == [("Z", "12,000")]
    values = [v.value for fv in k1.fields.values() for v in (fv if isinstance(fv, list) else [fv])]
    assert "77,777" not in values and "88,888" not in values


def test_an_unclear_page_starts_no_partner_and_is_named(tmp_path):
    results = read(tmp_path, ALPHA, LOOKALIKE, BRAVO)
    assert names(results) == ["Test Partner Alpha", "Test Partner Bravo"]
    assert any("Page 2 may be the first page of another K-1" in m for m in messages(results[0]))


def test_a_pdf_without_any_clear_form_page_says_so(tmp_path):
    [k1] = read(tmp_path, COVER_LETTER, LOOKALIKE)
    assert any("No page" in m and "Schedule K-1 (Form 1065)" in m for m in messages(k1))
    assert "Page 2" in " ".join(messages(k1))      # the page most like the form
    assert not any(v.value for fv in k1.fields.values() for v in (fv if isinstance(fv, list) else [fv]))


def lines(*texts):
    return [(36, 30 + 20 * i, t) for i, t in enumerate(texts)]


TITLE = "Schedule K-1 (Form 1065) 2024"
AMOUNTS = ["Ordinary business income (loss) 99,999", "Interest income 77,777", "Section 179 deduction 6,666",
           "Beginning capital account 1,000", "Ending capital account 2,000"]
LETTERED = ["A Partnership's employer identification number 00-1111111", "E Partner's SSN or TIN 000-11-2345",
            "F Name, address, city, state, and ZIP code"]


@pytest.mark.parametrize("before", [[], [COVER_LETTER], [[]]], ids=["alone", "cover letter", "blank page"])
def test_a_statement_without_its_k1_fills_no_box(tmp_path, before):
    page = lines(TITLE, "Box 20 and other details - Supplemental Statement",
                 "Partner: Test Partner Alpha 000-11-2345", *AMOUNTS)
    [k1] = read(tmp_path, *before, page)
    assert not any(v.value for fv in k1.fields.values() for v in (fv if isinstance(fv, list) else [fv]))
    assert messages(k1)


@pytest.mark.parametrize("heading", ["STMT 1", "Statement-A", "Statement/Footnote", "Schedule of Activities", "Detail",
                                     "State K-1 Equivalent", "Section 199A Information", "Partner's basis"])
def test_a_page_with_some_lettered_items_is_no_partner(tmp_path, heading):
    results = read(tmp_path, ALPHA, lines(TITLE, heading, *LETTERED, *AMOUNTS), BRAVO)
    assert names(results) == ["Test Partner Alpha", "Test Partner Bravo"]
    assert "Page 2" in " ".join(pages_message(results[0]))


def test_references_to_items_are_not_the_items(tmp_path):
    page = lines(TITLE, "STMT 3 - Item K1 and L detail", "Item A - Partnership's employer identification number",
                 "Item B - Partnership's name, address", "Item E - Partner's SSN or TIN 000-11-2345",
                 "Item F - Name, address, city", "Item J - Partner's share of profit, loss, and capital",
                 "Item K1 - Partner's share of liabilities", "Ending capital account 55,555")
    results = read(tmp_path, ALPHA, page, BRAVO)
    assert names(results) == ["Test Partner Alpha", "Test Partner Bravo"]


@pytest.mark.parametrize("change", [{"partner_address": "8865 Sample Ave"}, {"partner_ssn": "000-22-8865"},
                                    {"partnership_ein": "00-1188650"}, {"box_1": "8865"}], ids=str)
def test_the_digits_8865_in_the_answers_do_not_hide_a_k1(tmp_path, change):
    from tests.pdfs.generate_fixtures import K1_2025_DEMO, build_flattened_2025_form
    with open(os.path.join(PDFS, "test_k1_partner3.pdf"), "rb") as f:
        form = f.read()
    text = [(x, y, size, change.get("partner_ssn", t) if re.fullmatch(r"000-\d\d-\d{4}", t)
             else change.get("partnership_ein", t) if re.fullmatch(r"00-\d{7}", t)
             else t.replace("00 Sample Ave", change.get("partner_address", "00 Sample Ave")))
            for x, y, size, t in K1_2025_DEMO["text"]]
    extra = {k: v for k, v in change.items() if k == "box_1"}
    path = tmp_path / "k1.pdf"
    path.write_bytes(build_flattened_2025_form(form, {**K1_2025_DEMO, **extra, "text": text}))
    if "box_1" not in change:
        assert next(iter(change.values())) in " ".join(t for *_, t in text)
    [k1] = extract_all_k1s(str(path))
    assert k1.partner_name == "Test Partner Demo" and k1.fields["box_2"].value


def test_a_statement_that_repeats_many_items_is_no_partner(tmp_path):
    labels = [f"{key.removeprefix('box_')} {d['label']} 7,777" for key, d in FIELD_MAP.items()
              if key.startswith("box_")][:10]
    page = lines(TITLE, "Supplemental Statement", *LETTERED, "B Partnership's name, address, city",
                 "G General partner or LLC", "J Partner's share of profit, loss, and capital", *labels)
    assert names(read(tmp_path, ALPHA, page, BRAVO)) == ["Test Partner Alpha", "Test Partner Bravo"]


def test_a_form_8865_k1_is_not_taken_for_a_1065_one(tmp_path):
    page = lines("Schedule K-1 (Form 8865) 2024 Final K-1", *LETTERED,
                 "B Partnership's name, address, city, state, and ZIP code",
                 "See the Instructions for Form 1065", *AMOUNTS)
    assert names(read(tmp_path, ALPHA, page)) == ["Test Partner Alpha"]


def test_pages_are_still_named_when_a_partner_fails(tmp_path, monkeypatch):
    import extractor.orchestrator as orchestrator

    def fail(*args, **kwargs):
        raise ValueError("boom")
    monkeypatch.setattr(orchestrator, "_extract_fields", fail)
    [k1] = read(tmp_path, ALPHA, STATEMENT)
    assert k1.errors and "Page 2" in " ".join(k1.warnings)


def test_every_page_is_read_or_named(tmp_path):
    pages = [COVER_LETTER, ALPHA, STATEMENT, LOOKALIKE, BRAVO, CODES_PAGE, QBI, CHARLIE]
    results = read(tmp_path, *pages)
    assert len(results) == 3
    assert sorted(i for r in results for i in r.pages_used) == list(range(len(pages)))
    text = " ".join(m for r in results for m in pages_message(r))
    for number in (1, 3, 4, 6, 7):
        assert str(number) in text


@pytest.mark.parametrize("path", sorted(glob.glob(os.path.join(PDFS, "*.pdf"))), ids=os.path.basename)
def test_every_page_of_every_fixture_is_still_a_partner(path):
    with pdfplumber.open(path) as pdf:
        pages = [(i, page.extract_words()) for i, page in enumerate(pdf.pages)]
    assert all(is_k1_header_page(words) for _, words in pages)
    groups = group_pages(pages)
    assert [g.main_page_index for g in groups] == [i for i, _ in pages]
    assert all(pages_message(r) == [] for r in extract_all_k1s(path))


def test_the_real_form_with_a_statement_word_near_the_top_is_a_partner():
    """The whole form is there, so one word can't turn it into an attachment."""
    from tests.conftest import make_word
    with pdfplumber.open(os.path.join(PDFS, "k1_2025_demo.pdf")) as pdf:
        words = pdf.pages[0].extract_words()
    assert is_k1_header_page([make_word("STATEMENT", 200, 30), *words])
