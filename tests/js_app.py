"""Run the real page and static/js/app.js under Node (see js/run_app.js).

Node is used only if it is already installed (GitHub's runners have it); nothing
is downloaded and the app itself never needs it.
"""
import json
import os
import shutil
import subprocess

import pytest

RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "js", "run_app.js")

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed")


def k1(file_id="f1", notes=(), problems=(), **kw) -> dict:
    """One /preview row. notes: (field, message) or (field, group, message)."""
    row = {
        "file_id": file_id, "source_file": "/tmp/x/demo.pdf", "tax_year": "2025",
        "partner_name": "Test Partner Alpha", "partnership_name": "Test Partnership Alpha LLC",
        "calibrated": True, "fields": {}, "warnings": [], "errors": [],
        "problems": list(problems),
        "notes": [{"field": n[0], "group": n[1] if len(n) == 3 else None, "message": n[-1]}
                  for n in notes],
    }
    return {**row, **kw}


def value(text, confidence="high", corrected=False, **kw) -> dict:
    return {"value": text, "confidence": confidence, "corrected": corrected, **kw}


def run_app(preview=(), steps=(), start=True, **scenario) -> dict:
    """Read some files (unless start is False), run the steps, and return what the page shows."""
    from app import app as flask_app
    html = flask_app.test_client().get("/").get_data(as_text=True)
    scenario = {"html": html, "preview": list(preview), "steps": [*([["start"]] if start else []), *steps], **scenario}
    done = subprocess.run(["node", RUNNER], input=json.dumps(scenario), text=True,
                          encoding="utf-8", capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)
