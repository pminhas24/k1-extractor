"""Run the real static/js/app.js under Node with a fake page (see js/run_app.js).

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


def run_app(**scenario) -> dict:
    done = subprocess.run(["node", RUNNER], input=json.dumps(scenario), text=True,
                          encoding="utf-8", capture_output=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)
