import json
import os
import pytest
from extractor.coordinate_validator import validate_coordinate, load_bounds


@pytest.fixture
def tmp_bounds_file(tmp_path):
    bounds = {
        "tax_year": "2024",
        "fields": {
            "box_1": {"page": 1, "x_min": 380, "x_max": 560, "y_min": 135, "y_max": 165},
        },
    }
    p = tmp_path / "bounds_2024.json"
    p.write_text(json.dumps(bounds))
    return str(tmp_path)


def test_validate_within_bounds(tmp_bounds_file):
    bounds = load_bounds("2024", config_dir=tmp_bounds_file)
    result = validate_coordinate("box_1", x=420, y=145, page=1, bounds=bounds)
    assert result == "high"


def test_validate_outside_bounds(tmp_bounds_file):
    bounds = load_bounds("2024", config_dir=tmp_bounds_file)
    result = validate_coordinate("box_1", x=100, y=50, page=1, bounds=bounds)
    assert result == "low"


def test_validate_unknown_field(tmp_bounds_file):
    bounds = load_bounds("2024", config_dir=tmp_bounds_file)
    result = validate_coordinate("box_99", x=100, y=100, page=1, bounds=bounds)
    assert result == "low"


def test_load_bounds_missing_file():
    bounds = load_bounds("1999", config_dir="/nonexistent/path")
    assert bounds is None


def test_validate_with_no_bounds():
    result = validate_coordinate("box_1", x=420, y=145, page=1, bounds=None)
    assert result == "low"
