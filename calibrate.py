"""
calibrate.py — Generate coordinate bounds from verified K-1 samples.

Usage:
    python calibrate.py <samples_dir> <tax_year>

    samples_dir: directory containing K-1 PDFs where all fields have been
                 manually verified to be correct.
    tax_year:    4-digit year string, e.g. 2024.

Output:
    config/bounds_<tax_year>.json

The script extracts label positions for every field in FIELD_MAP across all
sample PDFs and records the average bounding box. The resulting JSON is used
by coordinate_validator.py in Pass 4.

Run this whenever you receive PDFs from a new tax year or new software vendor.
"""

import json
import os
import sys
from collections import defaultdict

import pdfplumber

from extractor.field_map import FIELD_MAP
from extractor.field_extractor import find_label_position
from extractor.page_grouper import group_pages


def calibrate(samples_dir: str, tax_year: str) -> dict:
    field_coords = defaultdict(list)

    pdf_paths = [
        os.path.join(samples_dir, f)
        for f in os.listdir(samples_dir)
        if f.lower().endswith(".pdf")
    ]

    if not pdf_paths:
        print(f"No PDFs found in {samples_dir}")
        sys.exit(1)

    for path in pdf_paths:
        print(f"  Scanning {os.path.basename(path)}...")
        try:
            with pdfplumber.open(path) as pdf:
                raw_pages = [(i, pdf.pages[i].extract_words()) for i in range(len(pdf.pages))]
                groups = group_pages(raw_pages)
                if not groups:
                    continue
                group = groups[0]
                page_indices = [group.main_page_index] + group.continuation_page_indices
                all_words = []
                for idx in page_indices:
                    all_words.extend(raw_pages[idx][1])

                for field_key, field_def in FIELD_MAP.items():
                    bbox = find_label_position(all_words, field_def["label"])
                    if bbox:
                        field_coords[field_key].append({
                            "x0": bbox["x0"], "top": bbox["top"],
                            "x1": bbox["x1"], "bottom": bbox["bottom"],
                            "page": 1,
                        })
        except Exception as e:
            print(f"  WARNING: Could not process {path}: {e}")

    bounds = {"tax_year": tax_year, "vendor": "generic", "fields": {}}
    for field_key, coords in field_coords.items():
        if not coords:
            continue
        # Use min/max across samples as the expected range, with 20-point padding.
        x_vals = [c["x0"] for c in coords]
        y_vals = [c["top"] for c in coords]
        bounds["fields"][field_key] = {
            "page": 1,
            "x_min": max(0, min(x_vals) - 20),
            "x_max": max(x_vals) + 20,
            "y_min": max(0, min(y_vals) - 20),
            "y_max": max(y_vals) + 20,
        }

    return bounds


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python calibrate.py <samples_dir> <tax_year>")
        sys.exit(1)

    samples_dir = sys.argv[1]
    tax_year = sys.argv[2]

    if not os.path.isdir(samples_dir):
        print(f"Error: {samples_dir} is not a directory")
        sys.exit(1)

    print(f"Calibrating bounds for tax year {tax_year} from: {samples_dir}")
    bounds = calibrate(samples_dir, tax_year)

    os.makedirs("config", exist_ok=True)
    out_path = os.path.join("config", f"bounds_{tax_year}.json")
    with open(out_path, "w") as f:
        json.dump(bounds, f, indent=2)

    print(f"Done. Wrote {len(bounds['fields'])} field bounds to {out_path}")
