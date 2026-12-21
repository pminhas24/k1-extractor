"""The repo must not carry stale packaged copies of itself."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_outdated_source_zip_is_gone():
    assert not os.path.exists(os.path.join(ROOT, "k1-extractor.zip"))


def test_no_zip_archives_in_the_working_tree():
    zips = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames
                       if d not in (".git", "build", "dist", ".venv", "venv", "__pycache__")]
        zips += [os.path.join(dirpath, f) for f in filenames if f.lower().endswith(".zip")]
    assert zips == []


def test_gitignore_keeps_zips_out_but_keeps_fixture_pdfs():
    with open(os.path.join(ROOT, ".gitignore"), encoding="utf-8") as f:
        lines = [l.strip() for l in f]
    assert "*.zip" in lines
    assert "!tests/pdfs/*.pdf" in lines   # GOAL item (d): fixtures stay committed
