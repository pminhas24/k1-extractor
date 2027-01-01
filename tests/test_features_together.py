"""The features of version 1.1 used together, and nothing of one K-1 showing up on another."""
import io
import json
import os
import re

from openpyxl import load_workbook

import app as app_module
import checks
import saved_work
from tests.fake_scans import SCAN, pdf
from tests.test_page_view import client, fixture, read  # noqa: F401  (client is a fixture)
from tests.test_part3_placement import gen
from tests.xl import find


def edit(client, k, key, value, **more):  # noqa: F811
    return client.post("/edit", json={"file_id": k["file_id"], "field_key": key, "value": value, **more})


def test_the_whole_way_through(client):  # noqa: F811
    """Upload, correct, review, save, start over, reopen, undo, compare, export."""
    rows = read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")), ("all.pdf", fixture("multi_partner.pdf")))
    last = client.get("/save").data
    edit(client, rows[0], "box_1", "1")
    edit(client, rows[0], "box_20", "5", code="AA")
    edit(client, rows[1], "tax_year", "2025")
    client.post("/reviewed", json={"file_id": rows[2]["file_id"], "reviewed": True})
    saved = client.get("/save").data
    client.post("/reset")
    client.post("/open", data=saved)
    rows = client.get("/preview").json
    assert [r["reviewed"] for r in rows] == [False, False, True, False]
    client.post("/undo", json={"file_id": rows[0]["file_id"]})       # the added code goes, Box 1 stays
    client.post("/compare", data=last)
    found = client.get("/compare").json
    assert len(found["pairs"]) == 4 and [p["id"] for p in found["pairs"]] == [r["file_id"] for r in rows]
    changed = {r["key"] for p in found["pairs"] for r in p["rows"] if not r["same"]}
    assert changed == {"box_1"}
    wb = load_workbook(io.BytesIO(client.get("/export").data))
    assert wb.sheetnames == ["K-1s", "Totals", "Compare", "Warnings"]
    assert find(wb["K-1s"], "Box 1").value == 1 and find(wb["K-1s"], "Tax year", 4).value in ("2025", 2025)
    assert "AA" not in json.dumps(client.get("/preview").json[0]["fields"]["box_20"])


def test_a_mark_on_one_k1_never_moves_to_another(client):  # noqa: F811
    rows = read(client, ("all.pdf", fixture("multi_partner.pdf")), ("demo.pdf", fixture("k1_2025_demo.pdf")))
    for k in rows:
        pages = {fv["page"] for v in k["fields"].values() for fv in (v if isinstance(v, list) else [v]) if fv["page"]}
        assert pages <= {k["form_page"]} if "form_page" in k else len(pages) == 1
        assert pages <= {p["number"] for p in k["pages"]}
    edit(client, rows[0], "box_1", "77")
    after = client.get("/preview").json
    assert [r["fields"] for r in after[1:]] == [r["fields"] for r in rows[1:]]


def test_opened_work_cannot_reach_a_page_of_an_earlier_pdf(client):  # noqa: F811
    (row,) = read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")))
    saved = client.get("/save").data
    assert client.get(f"/page/{row['file_id']}/1").status_code == 200
    client.post("/open", data=saved)
    (now,) = client.get("/preview").json
    assert client.get(f"/page/{row['file_id']}/1").status_code == 404
    assert client.get(f"/page/{now['file_id']}/1").status_code == 404


def test_opening_and_comparing_write_nothing_to_disk(client, monkeypatch, tmp_path):  # noqa: F811
    read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")))
    saved = client.get("/save").data + b" " * 3_000_000      # larger than any form is kept in memory
    opened, real = [], open

    def watching(file, mode="r", *a, **kw):
        if any(c in str(mode) for c in "wax+"):
            opened.append(str(file))
        return real(file, mode, *a, **kw)
    monkeypatch.setattr("builtins.open", watching)
    monkeypatch.setattr("tempfile.SpooledTemporaryFile.rollover", lambda self: opened.append("spooled"))
    assert client.post("/open", data=saved).status_code == 200
    assert client.post("/compare", data=saved).status_code == 200
    for url in ("/print", "/export/csv", "/save"):
        client.get(url)
    assert opened == []


def test_start_over_leaves_nothing_in_memory(client):  # noqa: F811
    read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")))
    client.post("/compare", data=client.get("/save").data)
    client.post("/reset")
    assert "Test Partner" not in repr(app_module._sessions)
    assert client.get("/save").status_code == 400 and client.get("/print").data.count(b"<article>") == 0


def test_an_opened_file_cannot_make_the_app_delete_a_folder(client, tmp_path):  # noqa: F811
    read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")))
    keep = tmp_path / "keep"
    keep.mkdir()
    data = json.loads(client.get("/save").data)
    data["files"] = [str(keep / "k1.pdf")]
    assert client.post("/open", data=json.dumps(data).encode()).status_code == 200
    client.post("/reset")
    assert keep.exists()


def test_ids_typed_into_other_fields_stay_out_of_every_warning(client):  # noqa: F811
    rows = read(client, ("all.pdf", fixture("multi_partner.pdf")), ("again.pdf", fixture("multi_partner.pdf")))
    edit(client, rows[0], "partner_name", "Someone Else")
    edit(client, rows[1], "tax_year", "2023")
    edit(client, rows[1], "final_k1", "Yes")
    notes = " ".join(n["message"] for r in client.get("/preview").json for n in r["notes"])
    assert "Someone Else" in notes
    assert not re.search(r"\d{2,3}-?\d{2,7}-?\d{0,4}(?=\D)(?<=\d{9})|\d{3}-\d{2}-\d{4}|\d{2}-\d{7}", notes)


def test_every_field_survives_saving(client):  # noqa: F811
    """A field added to the form later must also be added to the saved file."""
    (row,) = read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")))
    k1 = json.loads(client.get("/save").data)["k1s"][0]
    assert set(k1["fields"]) == set(row["fields"]) == set(saved_work.FIELDS)


def test_a_reading_error_never_shows_its_raw_text(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(app_module, "extract_all_k1s", lambda path: 1 / 0)
    (row,) = read(client, ("x.pdf", gen.build_pdf([[]])))
    assert "zero" not in row["problems"][0]
    saved = client.get("/save").data
    assert b"zero" not in saved and client.post("/open", data=saved).status_code == 200
    assert os.path.basename(row["source_file"]) == "k1.pdf"


SCREENS = ("/export", "/export?layout=tabs", "/export?layout=files", "/export/csv", "/print", "/save")


def test_a_scan_goes_through_every_feature(client):  # noqa: F811
    """Typed in by hand, reviewed, undone, saved, opened, compared and exported; its warning stays."""
    rows = read(client, ("scan.pdf", pdf([SCAN])), ("demo.pdf", fixture("k1_2025_demo.pdf")))
    scan = rows[0]
    assert "looks like a scan" in scan["notes"][0]["message"] and scan["form"] == ""
    for key, value in (("partner_name", "Typed Partner"), ("box_4a", "5"), ("box_4c", "7"), ("final_k1", "Yes"),
                       ("capital_ending", "9"), ("item_j_profit_ending", "12.5"), ("box_1", "3")):
        assert edit(client, scan, key, value).status_code == 200
    assert client.post("/reviewed", json={"file_id": scan["file_id"], "reviewed": True}).status_code == 200
    now = client.get("/preview").json[0]
    notes = " ".join(n["message"] for n in now["notes"])
    assert now["reviewed"] and "scan" in notes and "Box 4c says 7" in notes and "not zero" in notes
    client.post("/undo", json={"file_id": scan["file_id"]})
    last = client.get("/save").data
    assert client.post("/open", data=last).status_code == 200
    now = client.get("/preview").json[0]
    assert now["fields"]["box_1"]["value"] == "" and now["fields"]["box_4c"]["value"] == "7"
    assert client.post("/compare", data=last).status_code == 200
    found = client.get("/compare").json
    assert [len(found[k]) for k in ("pairs", "only_now", "only_last")] == [1, 1, 1]      # the scan has no ID numbers
    assert all(client.get(url).status_code == 200 for url in SCREENS)
    assert b"Typed Partner" in client.get("/export/csv").data and b"scan" in client.get("/print").data


def test_warnings_hide_id_numbers_but_not_amounts():
    def shown(warning):
        k = {"partner_ein": "000-55-2025", "partnership_ein": "", "partner_name": "", "partnership_name": "",
             "tax_year": "2025", "errors": [], "fields": {}, "warnings": [warning]}
        return checks.all_warnings({"a": k})["a"][0]
    for text in ('item_j_profit_ending: found "000-55-2025", no', "box_20: found 000 55 2025, no",
                 "box_1: found 000552025, no", 'partner_ein: found "000 55 202", no'):
        assert "[ID number]" in shown(text) and not re.search(r"55.?20", shown(text)), text
    for text in ("box_1: found 123456789, no", 'item_j_profit_ending: found "12.3456789", no',
                 "box_1: found 1,234 and 5,678, no"):
        assert shown(text) == text


def test_every_value_the_app_accepts_can_be_opened_again(client):  # noqa: F811
    rows = read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")), ("bad.pdf", b"%PDF-1.4 nothing"))
    assert edit(client, rows[0], "box_20", "5", code="ABCDEFGHIJK").status_code == 400
    assert edit(client, rows[0], "box_20", "5", code="  ").status_code == 400
    assert edit(client, rows[0], "box_1", "\ud800").status_code == 400
    assert edit(client, rows[1], "tax_year", "2025").status_code == 404
    assert client.post("/open", data=client.get("/save").data).status_code == 200


def test_withdrawals_change_the_same_on_screen_and_in_excel(client):  # noqa: F811
    (row,) = read(client, ("demo.pdf", fixture("k1_2025_demo.pdf")))
    edit(client, row, "capital_withdrawals", "(7,000)")
    last = client.get("/save").data
    for text, change in (("7,500", "-500"), ("7,000", "0")):
        edit(client, row, "capital_withdrawals", text)
        client.post("/compare", data=last)
        (found,) = [r for r in client.get("/compare").json["pairs"][0]["rows"] if r["key"] == "capital_withdrawals"]
        assert (found["last"], found["now"], found["change"]) == ("(7,000)", f"({text})", change)
    edit(client, row, "capital_withdrawals", "7,500")
    sheet = load_workbook(io.BytesIO(client.get("/export").data))["Compare"]
    (cells,) = [[c.value for c in r] for r in sheet.iter_rows() if "Withdrawals" in str(r[1].value)]
    assert cells[2:5] == [-7000, -7500, -500]
