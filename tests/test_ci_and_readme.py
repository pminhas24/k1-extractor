"""README + CI (GOAL constraint 2 still holds: requirements.txt stays frozen and
PyInstaller is build-only, installed only inside the CI build job)."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "ci.yml")


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def test_requirements_stay_frozen_and_pyinstaller_is_build_only():
    reqs = [l.strip() for l in _read("requirements.txt").splitlines() if l.strip()]
    assert reqs == ["flask==3.0.3", "pdfplumber==0.11.4", "openpyxl==3.1.5", "pytest==8.2.2"]
    assert not any("pyinstaller" in l.lower() for l in reqs)


def test_ci_runs_the_full_test_suite():
    wf = _read(".github", "workflows", "ci.yml")
    assert "pull_request" in wf
    assert "pip install -r requirements.txt" in wf
    assert "python -m pytest tests/" in wf


def test_ci_builds_the_windows_exe_as_an_artifact():
    wf = _read(".github", "workflows", "ci.yml")
    assert "windows-latest" in wf
    assert "python -m PyInstaller k1_extractor.spec" in wf
    assert "actions/upload-artifact" in wf
    assert "K1Extractor-windows" in wf
    assert "dist/K1Extractor.exe" in wf
    # The exe is smoke-tested against a synthetic fixture before upload.
    assert "smoke_test_exe.py" in wf
    assert os.path.exists(os.path.join(ROOT, ".github", "scripts", "smoke_test_exe.py"))


def test_ci_has_read_only_token():
    wf = _read(".github", "workflows", "ci.yml")
    assert "permissions:\n  contents: read" in wf


def test_readme_covers_exe_source_tests_and_build():
    readme = _read("README.md")
    for needle in ("K1Extractor.exe", "docs/v1/USER_GUIDE.md", "python app.py",
                   "python -m pytest tests/", "k1_extractor.spec", "offline"):
        assert needle in readme, needle
