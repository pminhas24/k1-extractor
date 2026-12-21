"""Docs must match what v1.0 actually ships."""
import os

DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "v1")


def _read(name):
    with open(os.path.join(DOCS, name), encoding="utf-8") as f:
        return f.read()


def test_user_guide_starts_with_the_exe():
    guide = _read("USER_GUIDE.md")
    first_section = guide.split("\n## ", 2)[1]
    assert first_section.startswith("Section 1:")
    assert "K1Extractor.exe" in first_section.splitlines()[0]
    # The .exe quick start comes before any Python install step.
    assert guide.index("K1Extractor.exe") < guide.index("Install Python")


def test_technical_doc_no_longer_says_multi_partner_or_exe_unsupported():
    tech = _read("TECHNICAL.md")
    assert "Multi-partner PDFs are not supported" not in tech
    assert "One partner per PDF" not in tech
    assert "groups[0]" not in tech
    assert "Packaging as a .exe (Future)" not in tech
    assert "Multi-partner PDFs are supported" in tech
    assert "k1_extractor.spec" in tech
