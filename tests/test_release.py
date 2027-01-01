"""Version 1.1: shown in the app, and described honestly."""
import os
import re

from app import app as flask_app
from version import VERSION

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def test_the_app_shows_its_version():
    assert VERSION == "1.1.0"
    page = flask_app.test_client().get("/").get_data(as_text=True)
    assert f"Version {VERSION}" in page


def test_release_notes_state_the_limits():
    # The limits of this version: Box 21 and Items J and N are read now, saved work is new.
    notes = _read("docs", "RELEASE_NOTES_v1.1.md")
    assert notes.startswith("# K-1 Extractor 1.1")
    for limit in ("scan", "attachment", "by hand", "Form 1065", "synthetic", "not signed", "Form 1120-S", "Form 1041",
                  "not encrypted", "a whole row", "without a warning is still possible"):
        assert limit in notes, limit


def test_no_document_claims_an_export_to_tax_software():
    for parts in (("docs", "RELEASE_NOTES_v1.0.md"), ("docs", "RELEASE_NOTES_v1.1.md"), ("docs", "v1", "USER_GUIDE.md"), ("README.md",)):
        for line in _read(*parts).splitlines():
            if re.search(r"ProConnect|Lacerte", line) and re.search(r"export|import", line, re.I):
                assert re.search(r"\b(not|no|never|doesn't|can't)\b", line, re.I), line
    assert "does not export to ProConnect or Lacerte" in _read("docs", "RELEASE_NOTES_v1.0.md")
    assert "does not export to ProConnect or Lacerte" in _read("docs", "RELEASE_NOTES_v1.1.md")
    assert "does not export to ProConnect or Lacerte" in _read("docs", "v1", "USER_GUIDE.md")


def test_the_user_guide_quotes_the_scan_message():
    guide = _read("docs", "v1", "USER_GUIDE.md")
    assert "This looks like a scan. Enter it by hand." in guide
    assert "Nothing could be read from this PDF" not in guide
