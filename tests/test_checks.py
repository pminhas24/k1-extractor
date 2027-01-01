"""Checks on one K-1 and between K-1s: warnings only, and never an ID number in them."""
import copy
import io
import re

import pytest

import checks
from tests.test_page_view import client, fixture, read  # noqa: F401  (client is a fixture)
from tests.test_part3_placement import _form_pdf, gen
from tests.xl import table
from openpyxl import load_workbook


def fv(value, confidence="high", corrected=False):
    return {"value": value, "confidence": confidence, "corrected": corrected}


def k1(partner="Test Partner Alpha", ssn="000-11-2345", firm="Test Fund LP", ein="00-1111111", year="2025", **fields):
    return {"partner_name": partner, "partner_ein": ssn, "partnership_name": firm, "partnership_ein": ein,
            "tax_year": year, "warnings": [], "errors": [],
            "fields": {k: v if isinstance(v, dict) else fv(v) for k, v in fields.items()}}


def own(**fields):
    return [w.split(":")[0] for w in checks.own_checks(k1(**fields))]


@pytest.mark.parametrize("a, b, c, warned", [
    ("100", "50", "150", False), ("100", "50", "151", True), ("1,000", "", "1,000", False), ("", "", "500", True),
    ("100", "50", "", True), ("", "", "", False), ("0", "", "", False), ("(100)", "150", "50", False),
    ("1,000.10", "0.20", "1,000.30", False), ("abc", "50", "150", False),
    (fv("", "low"), "50", "150", False), (fv("", "low", True), "50", "150", True)])
def test_box_4c_is_the_sum(a, b, c, warned):
    assert own(box_4a=a, box_4b=b, box_4c=c) == (["box_4c"] if warned else [])


@pytest.mark.parametrize("a, b, warned", [("100", "100", False), ("100", "101", True), ("", "5", True), ("5", "", False),
                                          (fv("", "low"), "5", False), ("x", "5", False)])
def test_box_6b_is_not_more_than_6a(a, b, warned):
    assert own(box_6a=a, box_6b=b) == (["box_6b"] if warned else [])


@pytest.mark.parametrize("final, ending, warned", [("Yes", "0", False), ("Yes", "10", True), ("Yes", "(10)", True),
                                                   ("No", "10", False), ("Yes", "", False)])
def test_a_final_k1_ends_at_zero(final, ending, warned):
    assert own(final_k1=final, capital_ending=ending) == (["capital_ending"] if warned else [])


def batch(*k1s):
    found = checks.batch_checks({f"f{i}": k for i, k in enumerate(k1s)})
    return [[w.split(":")[0] for w in found.get(f"f{i}", [])] for i in range(len(k1s))]


def test_the_same_k1_twice():
    assert batch(k1(), k1(partner="TEST PARTNER ALPHA.", ssn="000112345")) == [["duplicate"]] * 2
    assert batch(k1(), k1(ein="00-2222222", firm="Other LP"), k1("Test Partner Bravo", "000-11-9999")) == [[]] * 3
    # Masked or missing numbers only count together with the name.
    masked = {"ssn": "XXX-XX-2345"}
    assert batch(k1(**masked), k1(**masked)) == [["duplicate"]] * 2
    assert batch(k1(**masked), k1("Test Partner Bravo", **masked)) == [[], []]
    assert batch(k1(ssn="", partner=""), k1(ssn="", partner="")) == [[], []]


def test_one_id_with_different_names():
    assert batch(k1(), k1("Test Partner Bravo", "000-11-9999", firm="Test Fund II LP")) == [["partnership_name"]] * 2
    assert batch(k1(), k1("Test Partner Bravo", ein="00-2222222")) == [["partner_name"]] * 2
    assert batch(k1(), k1("test partner  alpha", ein="00-2222222")) == [[], []]


def test_mixed_years():
    others = [k1(f"Test Partner {c}", f"000-11-000{i}") for i, c in enumerate("ABC")]
    assert batch(*others, k1(year="2024")) == [[], [], [], ["tax_year"]]
    assert batch(others[0], k1(year="2024")) == [["tax_year"]] * 2
    assert batch(others[0], k1(year="unknown")) == [[], []]


def test_an_unreadable_pdf_takes_no_part():
    bad = {**k1(), "errors": ["x"], "fields": {}}
    assert batch(k1(), bad, bad) == [[], [], []]


def test_warnings_have_no_id_numbers_and_change_nothing():
    k1s = {str(i): k for i, k in enumerate([k1(), k1(), k1("Test Partner Bravo", firm="Other LP", year="2024",
                                                            final_k1="Yes", capital_ending="5", box_4a="1")])}
    before = copy.deepcopy(k1s)
    text = " ".join(w for ws in checks.all_warnings(k1s).values() for w in ws)
    assert k1s == before and "duplicate" in text and "tax_year" in text
    assert not re.search(r"\d{3}-?\d{2}-?\d{4}|\d{2}-?\d{7}", text)


def test_checks_reach_the_screen_and_excel_and_follow_a_correction(client, tmp_path):  # noqa: F811
    path = _form_pdf(tmp_path, {**gen.K1_2025_DEMO, "box_4a": "100", "box_4c": "150"})
    with open(path, "rb") as f:
        data = f.read()
    rows = read(client, ("a.pdf", data), ("b.pdf", fixture("drake.pdf")))
    assert [n["field"] for n in rows[0]["notes"]] == ["box_4c", "tax_year"]
    assert [n["field"] for n in rows[1]["notes"]] == ["tax_year"]
    wb = load_workbook(io.BytesIO(client.get("/export?layout=tabs").data))
    assert len(table(wb["Warnings"])) == 3
    client.post("/edit", json={"file_id": rows[0]["file_id"], "field_key": "box_4b", "value": "50"})
    client.post("/edit", json={"file_id": rows[1]["file_id"], "field_key": "tax_year", "value": "2025"})
    assert [r["notes"] for r in client.get("/preview").json] == [[], []]


def test_each_partner_of_one_pdf_is_compared(client):  # noqa: F811
    rows = read(client, ("all.pdf", fixture("multi_partner.pdf")), ("again.pdf", fixture("multi_partner.pdf")))
    assert all("2 times" in r["notes"][0]["message"] for r in rows) and len(rows) == 6
