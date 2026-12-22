"""Editing a capital amount checks the capital account total again."""
import io

import pytest
from openpyxl import load_workbook

from extractor.models import FieldValue
from extractor.orchestrator import _capital_total_warning
from tests.test_hand_correction import client, _seed  # noqa: F401 (fixture)

KEYS = ("beginning", "contributions", "net_income", "other", "withdrawals", "ending")
ADDS_UP = ("18,500", "5,000", "31,950", "0", "(7,500)", "47,950")
WRONG_ENDING = (*ADDS_UP[:5], "50,000")
OTHER_WARNING = "box_14: found 31,950 with no code letter."


@pytest.fixture
def k1(client):  # noqa: F811
    """A K-1 with these capital amounts and the warnings the extractor gives them."""
    def open_k1(amounts):
        from app import _sessions
        fields = {f"capital_{k}": FieldValue(v, "high") for k, v in zip(KEYS, amounts)}
        total = _capital_total_warning(fields)
        _seed([w for w in (OTHER_WARNING, total) if w])
        _sessions["test-session"]["results"]["f1"]["fields"].update(
            {k: {"value": fv.value, "confidence": "high", "corrected": False} for k, fv in fields.items()})
        return _row(client)
    return open_k1


def _row(client):  # noqa: F811
    return client.get("/preview").get_json()[0]


def _edit(client, key, value):  # noqa: F811
    resp = client.post("/edit", json={"file_id": "f1", "field_key": key, "value": value})
    assert resp.status_code == 200
    return _row(client)


def _capital(row):
    return [w for w in row["warnings"] if w.startswith("capital_account:")]


def test_the_warning_goes_when_the_numbers_add_up(client, k1):  # noqa: F811
    assert "ending capital account is 50,000" in _capital(k1(WRONG_ENDING))[0]
    row = _edit(client, "capital_ending", "47,950")
    assert row["warnings"] == [OTHER_WARNING]
    assert not any(n["group"] == "capital" for n in row["notes"])


def test_the_totals_are_updated_when_they_still_differ(client, k1):  # noqa: F811
    k1(WRONG_ENDING)
    row = _edit(client, "capital_contributions", "6,000")
    (warning,) = _capital(row)
    assert "comes to 48,950, but the ending capital account is 50,000" in warning
    assert "as printed" not in warning
    (note,) = [n for n in row["notes"] if n["group"] == "capital"]
    assert "48,950" in note["message"]
    book = load_workbook(io.BytesIO(client.get("/export").data))
    texts = [str(c) for r in book["Warnings"].iter_rows(values_only=True) for c in r]
    assert sum("comes to" in t for t in texts) == 1 and any("48,950" in t for t in texts)


@pytest.mark.parametrize("key", [f"capital_{k}" for k in KEYS])
def test_the_warning_appears_when_an_edit_breaks_a_correct_total(client, k1, key):  # noqa: F811
    assert _capital(k1(ADDS_UP)) == []
    assert len(_capital(_edit(client, key, "1"))) == 1


@pytest.mark.parametrize("text", ["7,500", "(7,500)", "-7,500"])
def test_withdrawals_count_the_same_however_they_are_typed(client, k1, text):  # noqa: F811
    k1((*ADDS_UP[:4], "9,000", "47,950"))
    assert _capital(_edit(client, "capital_withdrawals", text)) == []


def test_editing_another_field_leaves_the_warning_alone(client, k1):  # noqa: F811
    before = _capital(k1(WRONG_ENDING))
    assert before and _capital(_edit(client, "box_1", "5")) == before
