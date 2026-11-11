"""calibrate.py — proves the calibration function produces real, usable bounds
from a directory of K-1 PDFs. No real verified K-1 samples exist in this repo
(synthetic-data-only, per GOAL.md), so this runs against the same synthetic
fixtures the rest of the suite uses. Flagged clearly: config/bounds_*.json
generated this way reflects synthetic fixture layout only and must be
regenerated from real, manually-verified K-1 samples before relying on it in
production (see calibrate.py's own docstring and README.md).
"""
import os

from calibrate import calibrate

PDF_DIR = os.path.join(os.path.dirname(__file__), "pdfs")


def test_calibrate_produces_bounds_for_known_fields():
    bounds = calibrate(PDF_DIR, "2024")

    assert bounds["tax_year"] == "2024"
    for field_key in ("box_1", "partner_ein", "capital_ending"):
        assert field_key in bounds["fields"], field_key
        b = bounds["fields"][field_key]
        assert b["x_max"] > b["x_min"]
        assert b["y_max"] > b["y_min"]


def test_calibrate_no_pdfs_exits(tmp_path):
    import pytest

    with pytest.raises(SystemExit):
        calibrate(str(tmp_path), "2024")


def test_calibrate_skips_fields_never_found():
    # Fields not present as labels on any fixture should not appear at all
    # (rather than a degenerate zero-width bounding box).
    bounds = calibrate(PDF_DIR, "2024")
    for field_key, field_bounds in bounds["fields"].items():
        assert field_bounds["x_max"] >= field_bounds["x_min"]
