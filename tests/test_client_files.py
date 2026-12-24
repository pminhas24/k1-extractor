"""No client PDF may outlive its extraction, however the app ends."""
import io
import os
import subprocess
import sys
import tempfile
import threading
import time

import pytest
from werkzeug.test import EnvironBuilder, run_wsgi_app

import app as app_module
import client_files

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PDFS = os.path.join(ROOT, "tests", "pdfs")


@pytest.fixture
def temp_root(tmp_path, monkeypatch):
    """A private temp folder, so these tests never touch the real one."""
    client_files.end_run()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    yield tmp_path
    client_files.end_run()


@pytest.fixture
def client(temp_root):
    app_module.app.config["TESTING"] = True
    app_module._sessions.pop("files-session", None)
    with app_module.app.test_client() as c:
        with c.session_transaction() as sess:
            sess["id"] = "files-session"
        yield c


def files_under(folder, ending=".pdf"):
    return [os.path.join(d, f) for d, _, fs in os.walk(folder) for f in fs if f.endswith(ending)]


def upload(client, *contents):
    data = {"files": [(io.BytesIO(c), f"k1_{i}.pdf") for i, c in enumerate(contents)]}
    return client.post("/upload", data=data, content_type="multipart/form-data").get_json()["file_ids"]


def read(client, ids):
    assert client.post("/extract", json={"file_ids": ids}).status_code == 200
    deadline = time.time() + 20
    while time.time() < deadline:
        statuses = client.get("/status").get_json()
        if all(statuses[i] not in ("pending", "extracting") for i in ids):
            return statuses
        time.sleep(0.02)
    pytest.fail("extraction did not finish")


def fixture_bytes(name="drake.pdf"):
    with open(os.path.join(PDFS, name), "rb") as f:
        return f.read()


# ---------------------------------------------------------------- after extraction

def test_pdf_is_gone_once_it_has_been_read(client, temp_root):
    ids = upload(client, fixture_bytes())
    assert len(files_under(temp_root)) == 1
    assert read(client, ids)[ids[0]] in ("done", "warning")
    assert files_under(temp_root) == []


@pytest.mark.parametrize("content", [b"", b"not a pdf", b"%PDF-1.4 broken", fixture_bytes()[:900]])
def test_pdf_is_gone_when_reading_fails(client, temp_root, content):
    read(client, upload(client, content))
    assert files_under(temp_root) == []


def test_pdf_is_gone_when_the_extractor_crashes(client, temp_root, monkeypatch):
    def crash(path):
        raise RuntimeError("boom")
    monkeypatch.setattr(app_module, "extract_all_k1s", crash)
    ids = upload(client, fixture_bytes())
    assert read(client, ids)[ids[0]] == "error"
    assert files_under(temp_root) == []


def test_each_pdf_goes_before_the_next_one_is_read(client, temp_root, monkeypatch):
    left = []

    def look(path):
        left.append(len(files_under(temp_root)))
        raise RuntimeError("stop")
    monkeypatch.setattr(app_module, "extract_all_k1s", look)
    read(client, upload(client, b"a", b"b", b"c"))
    assert left == [3, 2, 1]


def test_reading_twice_keeps_results_and_corrections(client):
    ids = upload(client, fixture_bytes())
    read(client, ids)
    client.post("/edit", json={"file_id": ids[0], "field_key": "box_1", "value": "7"})
    read(client, ids)
    time.sleep(0.2)
    k1 = client.get("/preview").get_json()[0]
    assert k1["problems"] == []
    assert k1["fields"]["box_1"]["value"] == "7"


def test_export_still_works_and_names_the_file(client):
    from openpyxl import load_workbook
    read(client, upload(client, fixture_bytes()))
    wb = load_workbook(io.BytesIO(client.get("/export?layout=tabs").data))
    assert "k1_0.pdf" in str([c.value for row in wb["Overview"] for c in row])


def test_start_over_while_reading_brings_nothing_back(client, temp_root, monkeypatch):
    started, go = threading.Event(), threading.Event()
    real = app_module.extract_all_k1s

    def slow(path):
        results = real(path)
        started.set()
        go.wait(10)
        return results
    monkeypatch.setattr(app_module, "extract_all_k1s", slow)
    ids = upload(client, fixture_bytes())
    client.post("/extract", json={"file_ids": ids})
    assert started.wait(10)
    client.post("/reset")
    go.set()
    time.sleep(0.5)
    assert client.get("/preview").get_json() == []
    assert client.get("/status").get_json() == {}
    assert files_under(temp_root) == []


def test_a_locked_pdf_is_deleted_as_soon_as_it_can_be(temp_root):
    folder = client_files.new_folder()
    path = os.path.join(folder, "k1.pdf")
    with open(path, "wb") as f:
        f.write(b"x")
        client_files.delete_folder(folder, wait=0)    # Windows refuses while it is open
    client_files.new_folder()                         # any later upload tries again
    assert not os.path.exists(path)


# --------------------------------------------------------- leftovers of earlier runs

_OTHER_RUN = """
import os, sys, tempfile
sys.path.insert(0, sys.argv[1]); tempfile.tempdir = sys.argv[2]
import client_files
client_files.start_run()
folder = client_files.new_folder()
with open(os.path.join(folder, "client.pdf"), "wb") as f: f.write(b"x")
print(folder, flush=True)
if sys.argv[3] == "die": os._exit(1)      # like closing the console: no exit handlers
sys.stdin.read()
"""


def _other_run(temp_root, how):
    proc = subprocess.Popen([sys.executable, "-c", _OTHER_RUN, ROOT, str(temp_root), how],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    return proc, proc.stdout.readline().strip()


def _finish(proc):
    proc.stdin.close()
    proc.wait(20)
    proc.stdout.close()


def test_leftovers_of_a_killed_run_go_at_the_next_start(temp_root):
    proc, folder = _other_run(temp_root, "die")
    _finish(proc)
    assert files_under(temp_root)
    client_files.start_run()
    assert files_under(temp_root) == []
    assert not os.path.exists(os.path.dirname(folder))


def test_a_second_copy_of_the_app_keeps_its_files(temp_root):
    proc, folder = _other_run(temp_root, "wait")
    try:
        client_files.start_run()
        assert os.path.exists(os.path.join(folder, "client.pdf"))
    finally:
        _finish(proc)


def test_other_programs_folders_are_never_touched(temp_root):
    keep = []
    for name, marker in [("tmpabc123", None), ("k1-extractor-mine", None),
                         ("tmpwithmarker", client_files.MARKER_TEXT),
                         ("k1-extractor-other", "something else"), ("k1-extractor-empty", "")]:
        folder = temp_root / name
        folder.mkdir()
        (folder / "important.pdf").write_bytes(b"x")
        if marker is not None:
            (folder / client_files.MARKER).write_text(marker)
        keep.append(folder / "important.pdf")
    (temp_root / "k1-extractor-file").write_text("a file, not a folder")
    client_files.start_run()
    assert all(p.exists() for p in keep)
    assert (temp_root / "k1-extractor-file").exists()


def test_a_link_to_another_folder_is_not_followed(temp_root, tmp_path_factory):
    target = tmp_path_factory.mktemp("documents")
    (target / "important.pdf").write_bytes(b"x")
    (target / client_files.MARKER).write_text(client_files.MARKER_TEXT)
    link = temp_root / "k1-extractor-link"
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)
    client_files.start_run()
    assert (target / "important.pdf").exists()


def test_closing_normally_leaves_nothing(temp_root):
    client_files.start_run()
    folder = client_files.new_folder()
    with open(os.path.join(folder, "a.pdf"), "wb") as f:
        f.write(b"x")
    client_files.end_run()
    assert list(temp_root.iterdir()) == []


def test_other_temp_files_of_a_run_are_kept_in_its_folder(temp_root):
    """openpyxl writes each sheet to a temp file first; a crash there must not
    leave it somewhere the next start doesn't look."""
    client_files.start_run(own_temp=True)
    try:
        with tempfile.NamedTemporaryFile(prefix="openpyxl.", delete=False) as f:
            name = f.name
        assert os.path.dirname(name) == client_files.run_folder()
    finally:
        client_files.end_run()
    assert not os.path.exists(name)
    assert tempfile.gettempdir() == str(temp_root)


# ---------------------------------------------------------------- who may ask

GOOD = [("127.0.0.1:5000", "5000"), ("localhost:5000", "5000"), ("LOCALHOST:61234", "61234"), ("localhost", "80")]
BAD = [("evil.example:5000", "5000"), ("127.0.0.1:5001", "5000"), ("localhost", "5000"), ("127.0.0.1", "5000"),
       ("127.0.0.1.evil.example:5000", "5000"), ("localhost:5000.evil.example", "5000"), ("0.0.0.0:5000", "5000"),
       ("[::1]:5000", "5000"), ("user@127.0.0.1:5000", "5000"), ("", "5000"), ("192.168.1.5:5000", "5000")]


def ask(method, host, port, path="/status", **headers):
    c = app_module.app.test_client(use_cookies=False)
    return c.open(path, method=method, headers=headers,
                  environ_overrides={"HTTP_HOST": host, "SERVER_PORT": port})


@pytest.mark.parametrize("host,port", GOOD)
def test_our_own_address_is_answered(host, port):
    assert ask("GET", host, port).status_code == 200


@pytest.mark.parametrize("path", ["/", "/preview", "/export", "/static/js/app.js"])
@pytest.mark.parametrize("host,port", BAD)
def test_any_other_host_is_refused(host, port, path):
    # Straight to the app: the test client can't handle some of these hosts itself.
    environ = EnvironBuilder(path=path).get_environ()
    environ.update(HTTP_HOST=host, SERVER_NAME="127.0.0.1", SERVER_PORT=port)
    assert run_wsgi_app(app_module.app.wsgi_app, environ)[1].startswith("403")


@pytest.mark.parametrize("origin", ["http://127.0.0.1:5000", "http://localhost:5000"])
def test_posts_from_our_own_page_work(origin):
    assert ask("POST", "127.0.0.1:5000", "5000", "/reset", Origin=origin).status_code == 200


# The check is a list of what is allowed, so these stand for every other site.
@pytest.mark.parametrize("path", ["/reset", "/upload", "/extract", "/edit"])
@pytest.mark.parametrize("origin", ["evil.example", "null", "", "http://127.0.0.1:5001", "https://127.0.0.1:5000",
                                    "http://127.0.0.1:5000.evil.example", "http://localhost:80"])
def test_posts_from_other_pages_are_refused(origin, path):
    assert ask("POST", "127.0.0.1:5000", "5000", path, Origin=origin).status_code == 403


def test_a_browser_post_without_origin_is_judged_by_its_fetch_site():
    def post(**headers):
        return ask("POST", "127.0.0.1:5000", "5000", "/reset", **headers).status_code
    assert post(**{"Sec-Fetch-Site": "cross-site"}) == 403
    assert post(**{"Sec-Fetch-Site": "same-site"}) == 403
    assert post(**{"Sec-Fetch-Site": "same-origin"}) == 200
    assert post() == 200       # not a browser: the exe smoke test


def test_a_missing_host_is_refused():
    environ = EnvironBuilder(path="/preview").get_environ()
    del environ["HTTP_HOST"]
    environ["SERVER_NAME"], environ["SERVER_PORT"] = "127.0.0.1", "5000"
    assert run_wsgi_app(app_module.app.wsgi_app, environ)[1].startswith("403")


def test_browser_is_told_not_to_keep_client_data(client):
    for path in ("/preview", "/export", "/status", "/"):
        assert "no-store" in client.get(path).headers["Cache-Control"], path


# ------------------------------------------------------------- odd names and requests

def test_a_very_long_file_name_uploads_and_keeps_its_name(client, temp_root):
    name = "y" * 230 + ".pdf"
    resp = client.post("/upload", data={"files": (io.BytesIO(fixture_bytes()), name)},
                       content_type="multipart/form-data")
    assert resp.status_code == 200
    # The client's file name is not on disk either.
    assert [os.path.basename(p) for p in files_under(temp_root)] == ["k1.pdf"]
    read(client, resp.get_json()["file_ids"])
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(client.get("/export?layout=tabs").data))
    assert name in str([c.value for row in wb["Overview"] for c in row])


def test_a_malformed_extract_request_leaves_no_file_waiting(client, temp_root):
    ids = upload(client, fixture_bytes())
    assert client.post("/extract", json={"file_ids": [ids[0], [1]]}).status_code == 400
    assert client.post("/extract", json={"file_ids": "abc"}).status_code == 400
    assert client.post("/extract", json=[1]).status_code == 400
    read(client, ids)
    assert files_under(temp_root) == []
