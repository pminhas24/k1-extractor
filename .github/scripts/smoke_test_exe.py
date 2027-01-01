"""CI-only smoke test for the frozen Windows app (never shipped, never imported).

Starts dist/K1Extractor.exe, uploads one synthetic fixture PDF through the
app's own local HTTP API on 127.0.0.1, waits for extraction, and checks a
known value. This proves the bundle starts, serves its templates, and that
pdfplumber/pdfminer data survived packaging, and that it can draw a page. Only localhost is contacted.

Usage: python .github/scripts/smoke_test_exe.py dist/K1Extractor.exe tests/pdfs/drake.pdf
"""
import http.cookiejar
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid

EXPECTED_BOX_1 = "1,100"   # tests/pdfs/drake.pdf (synthetic)


def _opener():
    return urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def _wait_for_url(log_path, deadline):
    """The app prints 'K-1 Extractor starting at http://127.0.0.1:PORT'."""
    while time.time() < deadline:
        try:
            with open(log_path, encoding="utf-8", errors="replace") as f:
                m = re.search(r"http://127\.0\.0\.1:\d+", f.read())
            if m:
                return m.group(0)
        except OSError:
            pass
        time.sleep(1)
    return "http://127.0.0.1:5000"   # default port when nothing was printed yet


def _get(opener, url, timeout=10):
    with opener.open(url, timeout=timeout) as resp:
        return resp.status, resp.read()


def _post_json(opener, url, payload):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with opener.open(req, timeout=30) as resp:
        return json.loads(resp.read())


def _post_file(opener, url, path):
    boundary = uuid.uuid4().hex
    with open(path, "rb") as f:
        content = f.read()
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; "
            f"filename=\"{os.path.basename(path)}\"\r\nContent-Type: application/pdf\r\n\r\n"
            ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}"})
    with opener.open(req, timeout=30) as resp:
        return json.loads(resp.read())


def main(exe, fixture):
    log_path = os.path.join(tempfile.mkdtemp(), "exe.log")
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    with open(log_path, "w") as log:
        proc = subprocess.Popen([exe], stdout=log, stderr=subprocess.STDOUT, env=env,
                                start_new_session=(os.name != "nt"))
    try:
        deadline = time.time() + 90
        base = _wait_for_url(log_path, time.time() + 30)
        opener = _opener()
        while True:
            try:
                status, page = _get(opener, base + "/")
                break
            except OSError:
                if time.time() > deadline or proc.poll() is not None:
                    raise SystemExit(f"app did not start at {base}")
                time.sleep(2)
        assert status == 200 and b"K-1 Extractor" in page, "index page not served"

        file_ids = _post_file(opener, base + "/upload", fixture)["file_ids"]
        _post_json(opener, base + "/extract", {"file_ids": file_ids})
        while True:
            statuses = json.loads(_get(opener, base + "/status")[1])
            if statuses and all(s not in ("pending", "extracting") for s in statuses.values()):
                break
            if time.time() > deadline:
                raise SystemExit(f"extraction did not finish: {statuses}")
            time.sleep(1)

        rows = json.loads(_get(opener, base + "/preview")[1])
        assert len(rows) == 1, rows
        assert rows[0]["errors"] == [], rows[0]["errors"]
        box_1 = rows[0]["fields"]["box_1"]["value"]
        assert box_1 == EXPECTED_BOX_1, f"box_1 = {box_1!r}"

        # The page beside the values: PDFium and Pillow must be in the bundle.
        (page,) = rows[0]["pages"]
        assert page["problem"] == "", page["problem"]
        status, picture = _get(opener, f"{base}/page/{rows[0]['file_id']}/{page['number']}")
        assert status == 200 and picture.startswith((b"\x89PNG", b"\xff\xd8")), "the page was not drawn"

        status, xlsx = _get(opener, base + "/export", timeout=30)
        assert status == 200 and xlsx[:2] == b"PK", "export is not an xlsx file"
        print(f"smoke test passed: {base}, box_1={box_1}, page {len(picture)} bytes, export {len(xlsx)} bytes")
    finally:
        # A onefile exe runs as a bootloader plus a child process: stop both.
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True)
        else:
            import signal
            os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=30)
        with open(log_path, encoding="utf-8", errors="replace") as f:
            print("---- app output ----\n" + f.read())


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
