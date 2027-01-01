"""The Totals tab, the CSV, the printed review sheets and the comparison with last year."""
import copy
import csv
import io
import json
import re
import zipfile

import pytest
from openpyxl import load_workbook

import compare
from excel.workbook_builder import ALL_FIELDS, Choice, build_csv, build_zip
from extractor.models import FieldValue, MultiCodeField
from tests.js_app import run_app
from tests.test_export_layouts import _everything_in, _k1
from tests.test_page_view import client, fixture, read  # noqa: F401  (client is a fixture)
from tests.xl import is_amber, reopen

ID, EIN = "000-12-3456", "00-7654321"
CHOOSE_NO_IDS = Choice("choose", frozenset(ALL_FIELDS) - {"partner_ein", "partnership_ein"})


def hv(text, confidence="high", corrected=False):
    return FieldValue(text, confidence, corrected=corrected)


def k1(i, firm="Test Fund LP", ein=EIN, year="2025", **fields):
    return _k1(i, partnership_name=firm, partnership_ein=ein, tax_year=year, warnings=[], fields=fields)


# ---------------------------------------------------------------------- totals

def totals(ws):
    """{block title: {item: [total, added, blank, unclear]}}"""
    blocks, title = {}, None
    for row in ws.iter_rows(min_row=4, values_only=True):
        if row[0] and not any(row[1:]):
            title = row[0] if row[0] not in ("1 K-1", "2 K-1s", "3 K-1s", "4 K-1s") and not row[0].startswith("EIN") else title
        elif row[0] and row[0] != "On the form":
            blocks.setdefault(title, {})[row[0]] = list(row[2:6])
    return blocks


def test_totals_leave_out_what_is_not_a_clear_amount():
    z = lambda text, c="high": [MultiCodeField("Z", text, c)]  # noqa: E731
    batch = [
        k1(1, box_1=hv("1,000.10"), box_2=hv("5", "low"), box_20=z("10"), item_j_profit_ending=hv("50")),
        k1(2, box_1=hv("(0.20)"), box_2=hv("7", "low", True), box_20=z("STMT")),
        k1(3, box_1=hv("", "not_found"), box_3=hv("see stmt"), box_20=[*z("1"), *z("2")]),
        k1(4, "Other LP", "00-1111111", box_1=hv("3"), capital_withdrawals=hv("50"))]
    got = totals(reopen(batch, "sheet")["Totals"])
    assert list(got) == ["All partnerships", "Test Fund LP", "Other LP"]
    assert got["All partnerships"]["Box 1"] == [1002.9, 3, 1, 0]
    assert got["Test Fund LP"]["Box 1"] == [999.9, 2, 1, 0]
    assert got["Test Fund LP"]["Box 2"] == [7, 1, 1, 1]
    assert got["Test Fund LP"]["Box 3"] == ["—", 0, 2, 1]
    assert got["Test Fund LP"]["Box 20 Z"] == [13, 2, 0, 1]
    assert got["Other LP"]["Item L"] == [-50, 1, 0, 0]
    assert not any(item.startswith("Item J") for item in got["All partnerships"])


def test_partnerships_with_a_masked_ein_are_not_mixed_up():
    batch = [k1(1, "A LP", "**-***4321", box_1=hv("1")), k1(2, "B LP", "**-***4321", box_1=hv("2"))]
    got = totals(reopen(batch)["Totals"])
    assert got["A LP"]["Box 1"][0] == 1 and got["B LP"]["Box 1"][0] == 2


def test_totals_say_what_makes_them_doubtful():
    batch = [k1(1), k1(2, year="2024"), _k1(3, errors=["x"], fields={})]
    batch[0].warnings = ["duplicate: twice"]
    text = " ".join(str(r[0]) for r in reopen(batch)["Totals"].iter_rows(values_only=True))
    assert "could not be read" in text and "more than once" in text and "different tax years" in text
    assert "Totals" not in reopen([k1(1)]).sheetnames


def test_the_zip_has_the_totals_in_one_file():
    archive = zipfile.ZipFile(io.BytesIO(build_zip([k1(1, box_1=hv("1")), k1(2, box_1=hv("2"))])))
    assert archive.namelist()[-1] == "Summary.xlsx"
    assert totals(load_workbook(io.BytesIO(archive.read("Summary.xlsx")))["Totals"])["Test Fund LP"]["Box 1"][0] == 3


# ------------------------------------------------------------------------- CSV

def rows_of(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def test_csv_has_one_row_for_each_k1():
    bad = k1(2, box_1=hv("", "low"), box_20=[MultiCodeField("A", "5", "high"), MultiCodeField("A", "6", "high")])
    rows = rows_of(build_csv([k1(1, box_1=hv("(1,234.50)"), item_j_profit_ending=hv("33.3")), bad,
                              _k1(3, errors=["x"], fields={})]))
    assert len(rows) == 3
    assert rows[0]["Box 1 Ordinary business income (loss)"] == "-1234.5"
    assert rows[1]["Box 1 Ordinary business income (loss)"] == "" and "Box 1" in rows[1]["What to check"]
    assert rows[1]["Status"] == "Check" and rows[2]["Status"] == "Could not be read"
    header = build_csv([bad]).decode("utf-8-sig").splitlines()[0]
    assert header.count("Box 20 A") == 2


@pytest.mark.parametrize("text", ["=1+1", "+1+1", "-1+1", "@SUM(A1)", " =1+1", "\t=1", "\r=1", "\uff1d1+1", '=HYPERLINK("x")'])
def test_csv_text_never_starts_a_formula(text):
    k = k1(1, box_1=hv(text))
    k.partner_name = text
    (row,) = rows_of(build_csv([k]))
    for value in row.values():
        assert not re.match(r"[=+@\t\r\uff1d]|-\D", value.lstrip(" ")) or value.startswith("'"), value


def test_unticked_ids_are_nowhere_in_any_format(client):  # noqa: F811
    read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")), ("all.pdf", fixture("multi_partner.pdf")))
    rows = client.get("/preview").json
    numbers = {r[k] for r in rows for k in ("partner_ein", "partnership_ein")} - {""}
    client.post("/edit", json={"file_id": rows[0]["file_id"], "field_key": "box_3", "value": rows[1]["partner_ein"]})
    client.post("/edit", json={"file_id": rows[0]["file_id"], "field_key": "partner_name", "value": f"Ann {rows[2]['partner_ein']}"})
    assert client.post("/compare", data=client.get("/save").data).status_code == 200
    fields = ",".join(CHOOSE_NO_IDS.picked)
    for url in ("/export/csv", "/print", "/export", "/export?layout=tabs", "/export?layout=files"):
        url += ("&" if "?" in url else "?") + f"show=choose&fields={fields}"
        data = client.get(url).data
        text = _everything_in(data) if data[:2] == b"PK" else data.decode("utf-8")
        for number in numbers:
            assert number not in text and number.replace("-", "") not in text, url


# ----------------------------------------------------------------------- print

def test_the_printed_sheet_has_values_corrections_and_warnings(client):  # noqa: F811
    (row, other) = read(client, ("<b>.pdf", fixture("k1_2025_demo.pdf")), ("d.pdf", fixture("drake.pdf")))
    was = row["fields"]["box_1"]["value"]
    client.post("/edit", json={"file_id": row["file_id"], "field_key": "box_1", "value": "<script>alert(1)</script>"})
    html = client.get("/print").get_data(as_text=True)
    assert "<script>alert" not in html and "&lt;script&gt;alert" in html and "<b>.pdf" not in html
    assert f"(read as {was})" in html and "different" not in html.split("<article>")[0]
    assert html.count("<article>") == 2 and "To check" in html      # two tax years
    assert client.get("/print?show=nonsense").status_code == 400


# --------------------------------------------------------------------- compare

def fv(value, confidence="high", corrected=False):
    return {"value": value, "confidence": confidence, "corrected": corrected}


def d(name="Test Partner Alpha", ssn=ID, ein=EIN, year="2025", **fields):
    base = {"capital_ending": fv("", "not_found"), "capital_beginning": fv("", "not_found")}
    return {"partner_name": name, "partner_ein": ssn, "partnership_name": "Test Fund LP", "partnership_ein": ein,
            "tax_year": year, "errors": [], "warnings": [],
            "fields": {**base, **{k: v if isinstance(v, (dict, list)) else fv(v) for k, v in fields.items()}}}


def pair(now, last):
    (found,) = compare.compare({"n": now}, {"l": last})["pairs"]
    return found, {r["item"]: (r["last"], r["now"], r["change"], r["note"]) for r in found["rows"]}


def test_compare_shows_last_this_and_change():
    found, rows = pair(d(box_1="1,500", box_2="5", box_5=fv("", "low"), box_20=[{"code": "Z", **fv("7")}]),
                       d(year="2024", box_1="(500.50)", box_3="9", box_5="1", box_20=[{"code": "A", **fv("3")}]))
    assert rows == {
        "Box 1": ("(500.50)", "1,500", "2,000.50", ""), "Box 2": ("", "5", "", compare.NEW),
        "Box 3": ("9", "", "", compare.EMPTIED), "Box 5": ("1", "", "", compare.UNCLEAR),
        "Box 20 A": ("3", "", "", compare.EMPTIED), "Box 20 Z": ("", "7", "", compare.NEW)}
    assert found["notes"] == []


@pytest.mark.parametrize("last, now, note", [
    ("100", "100.00", None), ("100", "101", "101"), ("100", "", "could not be compared"), ("", "", None),
    (fv("", "low"), "", "could not be compared"), ("100", "abc", "could not be compared"), ("(5)", "5", "-5")])
def test_last_ending_capital_is_this_beginning(last, now, note):
    found, _ = pair(d(capital_beginning=now), d(year="2024", capital_ending=last))
    assert (note in found["notes"][0] if note else found["notes"] == [])


@pytest.mark.parametrize("year, text", [("2025", "Both are for 2025"), ("2022", "not for one year"), ("unknown", "missing")])
def test_years_that_are_not_a_year_apart_are_named(year, text):
    found, _ = pair(d(), d(year=year))
    assert text in found["notes"][0]


def test_the_same_percentage_is_no_change():
    _, rows = pair(d(item_j_profit_ending="33.333333"), d(year="2024", item_j_profit_ending="33.333333"))
    assert rows["Item J"][2:] == ("0", "")


def test_never_matched_by_name_alone():
    last = {"a": d(year="2024", ssn="000-99-9999"), "b": d(year="2024", ein="00-1111111"), "c": d(year="2024", ssn="")}
    got = compare.compare({"n": d()}, last)
    assert got["pairs"] == [] and len(got["only_last"]) == 3 and len(got["only_now"]) == 1
    assert all(r["reason"] for r in got["only_last"] + got["only_now"])
    # A masked number counts only with the same name.
    masked = d(ssn="XXX-XX-3456")
    assert len(compare.compare({"n": masked}, {"l": d(year="2024", ssn="***-**-3456")})["pairs"]) == 1
    assert compare.compare({"n": masked}, {"l": d("Test Partner Bravo", "XXX-XX-3456", year="2024")})["pairs"] == []


def test_two_candidates_are_not_guessed():
    got = compare.compare({"n": d()}, {"a": d(year="2024"), "b": d(year="2024", box_1="1")})
    assert got["pairs"] == [] and "More than one" in got["only_now"][0]["reason"] and len(got["only_last"]) == 2
    unread = {**d(), "errors": ["x"], "fields": {}}
    assert compare.compare({"n": unread}, {"a": d()})["only_now"][0]["reason"].startswith("This PDF could not be read.")


@pytest.fixture
def compared(client):  # noqa: F811
    """This year's demo K-1 open beside last year's version of it."""
    rows = read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")), ("all.pdf", fixture("multi_partner.pdf")))
    last = json.loads(client.get("/save").data)
    last["k1s"][0]["fields"]["tax_year"]["value"] = "2024"
    last["k1s"][0]["fields"]["box_1"]["value"] = "=1+1"
    last["k1s"] = last["k1s"][:1]
    last["files"] = ["last.pdf"]
    return rows, client.post("/compare", data=json.dumps(last).encode())


def test_compare_through_the_app_and_into_excel(client, compared):  # noqa: F811
    rows, answer = compared
    assert len(answer.json["pairs"]) == 1 and len(answer.json["only_now"]) == 3
    before = client.get("/preview").json
    for url in ("/export", "/export?layout=tabs"):
        wb = load_workbook(io.BytesIO(client.get(url).data))
        cells = [c for row in wb["Compare"].iter_rows() for c in row]
        (formula,) = [c for c in cells if c.value == "=1+1"]
        assert formula.data_type == "s" and any(is_amber(c) for c in cells)
        assert any("No K-1 from last year" in str(c.value) for c in cells)
    archive = zipfile.ZipFile(io.BytesIO(client.get("/export?layout=files").data))
    assert "Compare" in load_workbook(io.BytesIO(archive.read("Summary.xlsx"))).sheetnames
    # A correction counts at once, and a refused file changes nothing.
    client.post("/edit", json={"file_id": rows[0]["file_id"], "field_key": "box_1", "value": "42"})
    assert next(r for r in client.get("/compare").json["pairs"][0]["rows"] if r["key"] == "box_1")["now"] == "42"
    assert client.post("/compare", data=b"{}").status_code == 400 and client.get("/compare").json["pairs"]
    assert len(before) == 4
    assert client.delete("/compare").json is None
    assert "Compare" not in load_workbook(io.BytesIO(client.get("/export").data)).sheetnames


def test_last_year_is_forgotten_at_start_over(client, compared):  # noqa: F811
    client.post("/reset")
    assert client.get("/compare").json is None


def test_the_compare_screen(client, compared):  # noqa: F811
    rows, answer = compared
    got = copy.deepcopy(answer.json)
    got["pairs"][0]["partner"] = "<img src=x>"
    out = run_app(rows, [["click", "btn-to-compare"]], comparison=got)
    summary, html, _ = out["compare"]
    assert out["screen"] == "compare" and out["step"] == ["step-review"]
    assert "1 K-1 matched, 3 only this year" in summary and "<img" not in html and "=1+1" in html
    assert run_app(rows, [["click", "btn-to-compare"], ["click", "btn-compare-back"]])["screen"] == "review"
    gone = run_app(rows, [["click", "btn-to-compare"], ["click", "btn-compare-back"], ["click", "btn-to-export"],
                          ["click", "btn-start-over"]], comparison=got)
    assert gone["compare"][1] == "" and gone["listHtml"] == ""      # no client data left in the page
    refused = run_app(rows, [["openLastYear", "x.k1work"]], failing={"/compare": 400})
    assert "damaged" in refused["compare"][2]


def test_csv_and_print_follow_the_choices_on_the_export_screen(client):  # noqa: F811
    rows = read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")))
    links = run_app(rows, [["click", "btn-to-export"], ["pick", "show-all"]])["links"]
    assert all("show=all" in link for link in links) and links[0].startswith("/export/csv") and links[1].startswith("/print")
