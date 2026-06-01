import json
import os


def load_bounds(tax_year: str, config_dir: str = "config") -> dict | None:
    """Load coordinate bounds for a given tax year. Returns None if file not found."""
    path = os.path.join(config_dir, f"bounds_{tax_year}.json")
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def validate_coordinate(field_key: str, x: float, y: float, page: int, bounds: dict | None) -> str:
    """
    Return 'high' if (x, y, page) falls within known bounds for field_key, else 'low'.
    Returns 'low' if bounds is None or field_key not in bounds.
    """
    if bounds is None:
        return "low"
    field_bounds = bounds.get("fields", {}).get(field_key)
    if field_bounds is None:
        return "low"
    if (
        field_bounds["page"] == page
        and field_bounds["x_min"] <= x <= field_bounds["x_max"]
        and field_bounds["y_min"] <= y <= field_bounds["y_max"]
    ):
        return "high"
    return "low"
