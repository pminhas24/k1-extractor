"""Schedule K-1 of Form 1120-S and Form 1041: named, never read.

The blank IRS forms are not in the repository, so these pages are only a title and a
few lines. They test that nothing is read, not how the real forms look."""
import io
import json

import pytest
from openpyxl import load_workbook

from extractor.orchestrator import extract_all_k1s
from extractor.page_grouper import other_form
from tests.conftest import make_line
from tests.js_app import run_app
from tests.test_page_view import client, fixture, read  # noqa: F401  (client is a fixture)
from tests.test_part3_placement import gen
from tests.xl import table


def page(title, *more):
    return [(36, 30, "Schedule K-1"), (36, 44, title), (320, 40, "Final K-1"), (36, 120, "1 Ordinary business income (loss)"),
            (250, 120, "12,345"), *more]


S_CORP, TRUST = page("(Form 1120-S) 2025"), page("(Form 1041) 2025")


def results(tmp_path, *pages):
    (tmp_path / "x.pdf").write_bytes(gen.build_pdf(list(pages)))
    return extract_all_k1s(str(tmp_path / "x.pdf"))


@pytest.mark.parametrize("lines, form", [(S_CORP, "1120-S"), (TRUST, "1041"), (page("(Form 1120S)"), "1120-S")])
def test_another_forms_k1_is_named_and_not_read(tmp_path, lines, form):
    (result,) = results(tmp_path, lines)
    assert (result.form, result.fields, result.errors) == (form, {}, [f"Unsupported form: {form}"])


def test_beside_a_1065_k1_it_is_a_warning_and_changes_no_value(tmp_path):
    k1 = gen.k1_page(gen.MULTI_PARTNER[0])
    (alone,), (both,) = results(tmp_path, k1), results(tmp_path, k1, S_CORP)
    assert both.fields == alone.fields and alone.form == both.form == "1065"
    (warning,) = both.warnings
    assert "Page 2" in warning and "Form 1120-S" in warning


def test_a_mention_further_down_is_not_a_title():
    assert other_form(make_line("Schedule K-1 (Form 1041)", 36, 300)) == ""
    assert other_form(make_line("Schedule K-1 (Form 1065) and Schedule K-1 (Form 1041)", 36, 30)) == ""


def test_a_mixed_batch_through_the_app(client):  # noqa: F811
    rows = read(client, ("s.pdf", gen.build_pdf([S_CORP])), ("t.pdf", gen.build_pdf([TRUST])),
                ("k.pdf", fixture("k1_2025_demo.pdf")), ("bad.pdf", b"x"))
    assert [r["form"] for r in rows] == ["1120-S", "1041", "1065", ""]
    assert "Form 1120-S" in rows[0]["problems"][0]
    listed = run_app(rows)["list"]
    assert ["Not supported" in k["text"] for k in listed] == [True, True, False, False]
    assert "Form 1065" in listed[2]["text"]
    wb = load_workbook(io.BytesIO(client.get("/export?layout=tabs").data))
    overview = table(wb["Overview"], "Partner")
    assert [r[0] for r in overview][:2] == ["Not read: Form 1120-S", "Not read: Form 1041"]
    assert [r[4] for r in overview] == ["1120-S", "1041", "1065", None]
    assert b"12,345" not in client.get("/export/csv").data and b"Form 1041" in client.get("/print").data
    saved = client.get("/save").data
    assert client.post("/open", data=saved).status_code == 200
    assert [r["problems"] for r in client.get("/preview").json] == [r["problems"] for r in rows]
    data = json.loads(saved)
    data["k1s"][2]["form"] = "1041"       # values under another form's name
    assert client.post("/open", data=json.dumps(data).encode()).status_code == 400
