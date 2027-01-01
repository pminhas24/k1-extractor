import copy
import datetime
import io
import os
import re
import sys
import uuid
import threading
import webbrowser

from flask import (
    Flask, request, jsonify, session, send_file, render_template
)
from werkzeug.utils import secure_filename

import checks
import client_files
import compare
import page_images
import saved_work
from version import VERSION
from extractor.orchestrator import extract_all_k1s, _capital_total_warning
from extractor.models import FieldValue, MultiCodeField
from extractor.field_map import FIELD_MAP
from excel.workbook_builder import (
    ALL_FIELDS, LAYOUTS, Choice, build_csv, build_workbook, build_zip, field_counts, review_sheets, workbook_bytes
)
from form_labels import GROUPS, field_options, problem_text, review_notes

# A PyInstaller onefile exe extracts bundled data (templates/, static/) into a
# temp dir at sys._MEIPASS -- Flask's default template/static path resolution
# via __name__ doesn't reliably find them there, so point at it explicitly.
_APP_ROOT = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))

app = Flask(
    __name__,
    template_folder=os.path.join(_APP_ROOT, "templates"),
    static_folder=os.path.join(_APP_ROOT, "static"),
)
app.secret_key = os.environ.get("FLASK_SECRET", os.urandom(24))

# Kept on the result itself too (headings, Excel).
_IDENTITY_KEYS = frozenset({"partner_name", "partner_ein", "partnership_name", "partnership_ein", "tax_year"})

# In-memory session store keyed by session UUID.
_sessions: dict = {}

# Pictures of the pages being reviewed: in memory only, see page_images.py.
_images = page_images.PageImages()


@app.before_request
def _refuse_other_sites():
    """Answer only requests made to this computer's own address, and changes only
    from the app's own page. Without this, a website open in the same browser could
    reach the app: by pointing its own name at 127.0.0.1, or by posting to it.

    SERVER_PORT is the port the server listens on, not something the request says."""
    port = request.environ.get("SERVER_PORT", "")
    host = request.environ.get("HTTP_HOST", "").lower()
    if host not in (f"127.0.0.1:{port}", f"localhost:{port}") and not (
            port == "80" and host in ("127.0.0.1", "localhost")):
        return "This address is not allowed. Open the address shown in the app's window.", 403
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("Origin")
        if origin is not None:
            allowed = origin.lower() in (f"http://127.0.0.1:{port}", f"http://localhost:{port}")
        else:
            # Browsers send Origin with every POST. Programs that aren't browsers
            # may leave it out; a browser that did would still say where it came from.
            allowed = request.headers.get("Sec-Fetch-Site") in (None, "same-origin")
        if not allowed:
            return "This request did not come from the app's own page.", 403


@app.after_request
def _keep_out_of_browser_cache(response):
    """Pages, values and exports hold client data: the browser must not store them."""
    response.headers["Cache-Control"] = "no-store"
    return response


def _cleanup_uploads(data: dict) -> None:
    """Delete the uploaded PDFs that were not read (the others are already gone)."""
    for upload in data.get("uploads", {}).values():
        if upload.get("opened"):
            continue      # from a saved-work file: there never was a PDF
        client_files.delete_folder(os.path.dirname(upload["path"]), wait=0)


def _image_owner(data: dict) -> str:
    return data.setdefault("image_owner", str(uuid.uuid4()))


def _forget_everything(data: dict) -> None:
    """Drop this session's K-1s, page pictures and uploads that weren't read."""
    _cleanup_uploads(data)
    for key in ("uploads", "results", "status", "corrections", "pages"):
        data[key] = {}
    data.pop("last_year", None)
    _images.drop(_image_owner(data))


def _get_session() -> dict:
    sid = session.get("id")
    if not sid or sid not in _sessions:
        sid = str(uuid.uuid4())
        session["id"] = sid
        _sessions[sid] = {"uploads": {}, "results": {}, "corrections": {}, "status": {}, "pages": {}}
    return _sessions[sid]


def _result_to_dict(result, boxes: bool = True) -> dict:
    """Serialize an ExtractionResult to a plain dict for JSON responses.

    boxes: False when positions don't fit the drawn page; then none is passed on."""
    def place(fv) -> dict:
        return {"page": fv.page, "box": list(fv.box)} if boxes and fv.box else {"page": 0, "box": None}

    fields = {}
    for key, fv in result.fields.items():
        if isinstance(fv, list):
            fields[key] = [
                {"code": mc.code, "value": mc.value, "confidence": mc.confidence, "corrected": mc.corrected,
                 **place(mc)}
                for mc in fv
            ]
        else:
            fields[key] = {
                "value": fv.value,
                "confidence": fv.confidence,
                "corrected": fv.corrected,
                **place(fv),
            }
    return {
        "source_file": result.source_file,
        "partner_name": result.partner_name,
        "partner_ein": result.partner_ein,
        "partnership_name": result.partnership_name,
        "partnership_ein": result.partnership_ein,
        "tax_year": result.tax_year,
        "vendor": result.vendor,
        "fields": fields,
        "warnings": result.warnings,
        "errors": result.errors,
        "calibrated": getattr(result, "calibrated", True),
        "form": result.form,
        "form_page": result.form_page,
        "pages_used": [i + 1 for i in result.pages_used],
        # For the Review screen: the values before any correction, what each
        # correction replaced (for undo), and whether a person ticked the K-1 off.
        "as_read": copy.deepcopy(fields),
        "history": [],
        "reviewed": False,
    }


def _dict_to_result(d: dict):
    """Reconstruct an ExtractionResult-like object from a serialized dict for workbook building."""
    from extractor.models import ExtractionResult
    fields = {}
    for key, fv in d["fields"].items():
        if isinstance(fv, list):
            fields[key] = [
                MultiCodeField(code=mc["code"], value=mc["value"], confidence=mc["confidence"],
                               corrected=mc.get("corrected", False))
                for mc in fv
            ]
        else:
            fields[key] = FieldValue(
                value=fv["value"],
                confidence=fv["confidence"],
                corrected=fv.get("corrected", False),
            )
    return ExtractionResult(
        source_file=d["source_file"],
        partner_name=d["partner_name"],
        partner_ein=d["partner_ein"],
        partnership_name=d["partnership_name"],
        partnership_ein=d["partnership_ein"],
        tax_year=d["tax_year"],
        vendor=d["vendor"],
        form=d.get("form", "1065"),
        pages_used=[],
        fields=fields,
        warnings=d["warnings"],
        errors=d["errors"],
        calibrated=d.get("calibrated", True),
    )


@app.route("/")
def index():
    return render_template("index.html", version=VERSION, field_options=field_options(),
                           groups=[{"id": gid, "title": title} for gid, title, _ in GROUPS])


@app.route("/reset", methods=["POST"])
def reset():
    _forget_everything(_get_session())
    return jsonify({"ok": True})


@app.route("/upload", methods=["POST"])
def upload():
    data = _get_session()
    _cleanup_uploads(data)
    file_ids = []
    for f in request.files.getlist("files"):
        fid = str(uuid.uuid4())
        tmp_dir = client_files.new_folder()
        safe_name = secure_filename(f.filename) or "upload.pdf"
        # A short fixed name: Windows limits the length of a path, and the client's
        # name has no business in the temp folder.
        path = os.path.join(tmp_dir, "k1.pdf")
        # The name the user knows the file by: safe_name can differ from it.
        label = re.split(r"[\\/]", f.filename or "")[-1] or safe_name
        # Listed before it is written, so a failed upload is cleaned up too.
        data["uploads"][fid] = {"path": path, "name": safe_name, "label": label}
        f.save(path)
        data["status"][fid] = "pending"
        file_ids.append(fid)
    return jsonify({"file_ids": file_ids})


@app.route("/extract", methods=["POST"])
def extract():
    data = _get_session()
    body = request.json
    if not body:
        return jsonify({"error": "JSON body required"}), 400
    file_ids = body.get("file_ids", []) if isinstance(body, dict) else None
    if not isinstance(file_ids, list) or not all(isinstance(fid, str) for fid in file_ids):
        return jsonify({"error": "file_ids must be a list of ids"}), 400
    # Each PDF is read once: it is deleted right afterwards.
    to_read = []
    for fid in file_ids:
        upload_info = data["uploads"].get(fid)
        if upload_info and not upload_info.get("read"):
            upload_info["read"] = True
            to_read.append((fid, upload_info))

    def _still_wanted(fid, upload_info):
        # Start over can come while a PDF is being read.
        return data["uploads"].get(fid) is upload_info

    owner = _image_owner(data)

    def _run():
        for fid, upload_info in to_read:
            if _still_wanted(fid, upload_info):
                data["status"][fid] = "extracting"
            try:
                # One PDF can hold several K-1s; store one result per partner.
                # A single-partner file keeps its upload fid as the result key;
                # multi-partner files get "fid:1", "fid:2", … so each row in
                # /preview is independently addressable by /edit.
                results = extract_all_k1s(upload_info["path"])
                result_ids = (
                    [fid] if len(results) == 1
                    else [f"{fid}:{i + 1}" for i in range(len(results))]
                )
                # The last moment to draw the pages: the PDF is deleted right after this.
                pages = {}
                if _still_wanted(fid, upload_info):
                    pages = page_images.draw(
                        upload_info["path"], {r.form_page for r in results},
                        lambda number, picture, is_form, fid=fid: _images.add(owner, fid, number, picture, is_form))
                found = {rid: _result_to_dict(result, boxes=pages.get(result.form_page, {}).get("exact", False))
                         for rid, result in zip(result_ids, results)}
                if any(r.errors for r in results):
                    status = "error"
                elif any(r.warnings for r in results):
                    status = "warning"
                else:
                    status = "done"
            except Exception as exc:
                status, pages = "error", {}
                found = {fid: {
                    "source_file": upload_info["path"],
                    "partner_name": "", "partner_ein": "",
                    "partnership_name": "", "partnership_ein": "",
                    "tax_year": "unknown", "vendor": "unknown", "form": "",
                    "fields": {}, "warnings": [],
                    "errors": [str(exc)],
                }}
            finally:
                client_files.delete_folder(os.path.dirname(upload_info["path"]))
            if _still_wanted(fid, upload_info):
                data["results"].update(found)
                data.setdefault("pages", {})[fid] = pages
                data["status"][fid] = status
            if not _still_wanted(fid, upload_info):
                _images.drop(owner, fid)

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return jsonify({"ok": True})


@app.route("/status")
def status():
    data = _get_session()
    return jsonify(data["status"])


def _pages_of(data: dict, fid: str, result: dict) -> list:
    """The pages that belong to one K-1: its form page and its own attachments."""
    drawn = data.get("pages", {}).get(fid.split(":")[0], {})
    return [{"number": n, "is_form": n == result.get("form_page"), "width": drawn[n]["width"],
             "height": drawn[n]["height"], "problem": drawn[n]["problem"]}
            for n in result.get("pages_used", []) if n in drawn]


@app.route("/page/<file_id>/<int:number>")
def page_picture(file_id, number):
    """One page of one K-1. Pages of another partner in the same PDF are refused."""
    data = _get_session()
    result = data["results"].get(file_id)
    picture = None
    if result and number in result.get("pages_used", []):
        picture = _images.get(_image_owner(data), file_id.split(":")[0], number)
    if picture is None:
        return "This page isn't available.", 404
    return send_file(io.BytesIO(picture[1]), mimetype=picture[0], max_age=0)


def _with_originals(result: dict) -> dict:
    """The fields as the screen needs them: a corrected value also says what was read
    from the PDF. "original" is None for a code that was added by hand."""
    as_read, fields = result.get("as_read", {}), {}
    for key, fv in result["fields"].items():
        read = as_read.get(key)
        if isinstance(fv, list):
            read = read if isinstance(read, list) else []
            fields[key] = [{**mc, "original": read[i]["value"] if i < len(read) else None}
                           if mc["corrected"] else mc for i, mc in enumerate(fv)]
        elif fv["corrected"]:
            fields[key] = {**fv, "original": read["value"] if isinstance(read, dict) else ""}
        else:
            fields[key] = fv
    return fields


@app.route("/preview")
def preview():
    data = _get_session()
    warnings = checks.all_warnings(data["results"])
    return jsonify([
        {
            **{k: v for k, v in result.items() if k not in ("as_read", "history")},
            "fields": _with_originals(result),
            "can_undo": bool(result.get("history")),
            "reviewed": result.get("reviewed", False),
            "file_id": fid,
            "pages": _pages_of(data, fid, result),
            # The same warnings and errors in plain English, tied to their field.
            "warnings": warnings[fid],
            "notes": review_notes(warnings[fid], result["fields"]),
            "problems": [problem_text(e) for e in result["errors"]],
        }
        for fid, result in data["results"].items()
    ])


def _recheck_capital_total(result: dict) -> None:
    """Redo the extractor's own capital account check after an amount is edited."""
    result["warnings"] = [w for w in result["warnings"] if not w.startswith("capital_account:")]
    warning = _capital_total_warning(_dict_to_result(result).fields)
    if warning:
        # No longer true once an amount has been typed in by hand.
        result["warnings"].append(warning.replace("The amounts are shown as printed. ", ""))


def _asked_k1() -> tuple:
    """(JSON body, the K-1 it names or None). The body is {} unless it is an object."""
    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    fid = body.get("file_id")
    return body, _get_session()["results"].get(fid) if isinstance(fid, str) else None


def _keep_identity(result: dict, key: str) -> None:
    """Names, ID numbers and the year are also on the result itself: keep them the same."""
    if key in _IDENTITY_KEYS:
        value = result["fields"][key]["value"]
        result[key] = value or "unknown" if key == "tax_year" else value


@app.route("/edit", methods=["POST"])
def edit():
    body, result = _asked_k1()
    if not body:
        return jsonify({"error": "JSON body required"}), 400
    field_key, new_value = body.get("field_key"), body.get("value")
    if not isinstance(field_key, str) or not isinstance(new_value, str) or not isinstance(
            body.get("code") or "", str):
        return jsonify({"error": "field_key, value and code must be text"}), 400
    # "—" is how the preview and Excel show a blank, never a value of its own.
    if str(new_value).strip() == "—":
        return jsonify({"error": "'—' is the blank placeholder, not a value"}), 400
    code = body.get("code")
    if code and (len(code) > saved_work.MAX_CODE or not code.strip()):
        return jsonify({"error": "this is not a letter code"}), 400
    if not saved_work.is_whole_text(new_value) or not saved_work.is_whole_text(code or ""):
        return jsonify({"error": "this text can't be saved"}), 400
    if result and not result.get("errors") and field_key == "tax_year" and field_key not in result["fields"]:
        year = result["tax_year"]      # a PDF that failed halfway has no such field yet
        result["fields"][field_key] = {"value": "" if year == "unknown" else year, "confidence": "high", "corrected": False}
    if len(new_value) > saved_work.MAX_TEXT:
        return jsonify({"error": "this text is too long"}), 400
    if not result or field_key not in result["fields"]:
        return jsonify({"error": "unknown file_id or field_key"}), 404

    fv = result["fields"][field_key]
    if field_key == "tax_year" and not saved_work.YEAR_RE.fullmatch(new_value):
        return jsonify({"error": "Enter the tax year as four digits, such as 2025."}), 400
    before = {"field": field_key, "value": copy.deepcopy(fv), "warnings": list(result.get("warnings", []))}
    changes_listed_code = False
    if code and not isinstance(fv, list) and FIELD_MAP[field_key].get("multi_code"):
        # The box's label wasn't found on the PDF, so it has no list of codes yet.
        fv = []
    if isinstance(fv, list):
        if not code:
            return jsonify({"error": f"'{field_key}' is a multi-code field; 'code' is required"}), 400
        same_code = [mc for mc in fv if mc["code"] == code]
        # A PDF can print one code twice; "occurrence" says which one was edited.
        occurrence = body.get("occurrence", 0)
        if same_code:
            if not isinstance(occurrence, int) or not 0 <= occurrence < len(same_code):
                return jsonify({"error": "unknown occurrence of this code"}), 404
            same_code[occurrence]["value"] = new_value
            same_code[occurrence]["corrected"] = True
            changes_listed_code = True
        elif not str(new_value).strip():
            return jsonify({"error": "a new code needs an amount"}), 400
        elif len(fv) >= saved_work.MAX_LIST:
            return jsonify({"error": "this box has too many codes"}), 400
        else:
            fv.append({"code": code, "value": new_value, "confidence": "high", "corrected": True})
            result["fields"][field_key] = fv
    else:
        fv["value"] = new_value
        fv["corrected"] = True
        _keep_identity(result, field_key)

    # A value corrected by hand has been checked by a person, so its own
    # warnings (Item G unreadable, low confidence, more than one amount, ...)
    # no longer apply. Other fields' warnings stay. So does a warning about an amount
    # without a code when a different code, already listed, was changed: that amount
    # is still missing until it is added.
    result["warnings"] = [
        w for w in result.get("warnings", [])
        if not (w.startswith(f"{field_key}:") and not changes_listed_code
                or w == f"low_confidence: {field_key}"
                or w.startswith(f"not_found: {field_key} "))
    ]
    if field_key.startswith("capital_"):
        _recheck_capital_total(result)
    result["history"] = [*result.get("history", []), before][-saved_work.MAX_LIST:]
    result["reviewed"] = False      # what was ticked off is no longer what is there

    return jsonify({"ok": True})


@app.route("/undo", methods=["POST"])
def undo():
    """Take back the last correction of one K-1, with the warnings it had cleared."""
    _, result = _asked_k1()
    if not result:
        return jsonify({"error": "unknown file_id"}), 404
    if not result.get("history"):
        return jsonify({"error": "nothing to undo"}), 400
    last = result["history"].pop()
    key = last["field"]
    result["fields"][key], result["warnings"] = last["value"], last["warnings"]
    _keep_identity(result, key)
    result["reviewed"] = False
    return jsonify({"ok": True, "field_key": key})


@app.route("/reviewed", methods=["POST"])
def reviewed():
    """Tick one K-1 off, or take the tick away."""
    body, result = _asked_k1()
    if not result:
        return jsonify({"error": "unknown file_id"}), 404
    if not isinstance(body.get("reviewed"), bool) or result["errors"]:
        return jsonify({"error": "a K-1 that could not be read can't be reviewed"}), 400
    result["reviewed"] = body["reviewed"]
    return jsonify({"ok": True})


def _labels(data: dict) -> dict:
    """{upload id: the PDF's name as the user knows it}"""
    return {fid: u.get("label", u["name"]) for fid, u in data["uploads"].items()}


@app.route("/save")
def save():
    """Everything on the Review screen as one file, without the PDFs."""
    data = _get_session()
    if not data["results"]:
        return jsonify({"error": "there is nothing to save"}), 400
    return send_file(io.BytesIO(saved_work.dump(data["results"], _labels(data))), mimetype="application/octet-stream",
                     as_attachment=True, download_name=f"K-1 work {datetime.date.today()}{saved_work.EXTENSION}", max_age=0)


def _sent_saved_work() -> tuple:
    """The saved-work file in the request's body, checked. Raises BadFile. It is sent as
    the plain body, because a form upload this large would pass through a temp file."""
    if not 0 < (request.content_length or 0) <= saved_work.MAX_SIZE:
        raise saved_work.BadFile(saved_work.TOO_LARGE if request.content_length else saved_work.NOT_OURS)
    return saved_work.load(request.get_data(cache=False))


@app.route("/open", methods=["POST"])
def open_saved():
    """Replace what is on the Review screen with a saved-work file, or change nothing."""
    try:
        names, results = _sent_saved_work()
    except saved_work.BadFile as exc:
        return jsonify({"error": str(exc)}), 400
    data = _get_session()
    _forget_everything(data)
    data["uploads"] = {fid: {"path": f"saved:{fid}", "name": name, "label": name, "read": True, "opened": True}
                       for fid, name in names.items()}
    data["results"] = results
    data["status"] = dict.fromkeys(names, "done")
    return jsonify({"files": names})


def _export_request() -> tuple:
    """(results, layout, choice, names) for an export URL. ValueError if it makes no sense."""
    data = _get_session()
    layout = request.args.get("layout", "sheet")
    show = request.args.get("show", "filled")
    picked = frozenset(filter(None, request.args.get("fields", "").split(",")))
    if layout not in LAYOUTS or show not in ("filled", "all", "choose") or not picked <= set(ALL_FIELDS):
        raise ValueError("unknown export choice")
    names = {u["path"]: u.get("label", u["name"]) for u in data["uploads"].values()}
    return _checked_results(data), layout, Choice(show, picked), names


def _checked_results(data: dict) -> list:
    warnings = checks.all_warnings(data["results"])
    return [_dict_to_result({**d, "warnings": warnings[fid]}) for fid, d in data["results"].items()]


def _comparison(data: dict) -> dict:
    """The comparison and last year's K-1s, for the Excel export. Empty when none is open."""
    last = data.get("last_year")
    if not last:
        return {}
    return {"comparison": compare.compare(data["results"], last["results"]),
            "last_year": [_dict_to_result(d) for d in last["results"].values()]}


@app.route("/compare", methods=["GET", "POST", "DELETE"])
def compare_years():
    """Last year's saved work beside the K-1s on Review. POST opens it, DELETE closes it."""
    data = _get_session()
    if request.method == "POST":
        try:
            _, results = _sent_saved_work()
        except saved_work.BadFile as exc:
            return jsonify({"error": str(exc)}), 400
        data["last_year"] = {"results": results}
    elif request.method == "DELETE":
        data.pop("last_year", None)
    last = data.get("last_year")
    return jsonify(compare.compare(data["results"], last["results"]) if last else None)


@app.route("/export/counts")
def export_counts():
    """What the export would show and hide, for the Export screen."""
    try:
        results, layout, choice, _ = _export_request()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(field_counts(results, layout, choice))


@app.route("/export")
def export():
    try:
        results, layout, choice, names = _export_request()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    compared = _comparison(_get_session())
    if layout == "files":
        content, name, mimetype = build_zip(results, choice, names, **compared), "k1_export.zip", "application/zip"
    else:
        content = workbook_bytes(build_workbook(results, layout, choice, names, **compared))
        name = "k1_export.xlsx"
        mimetype = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return send_file(io.BytesIO(content), mimetype=mimetype, as_attachment=True, download_name=name, max_age=0)


@app.route("/export/csv")
def export_csv():
    try:
        results, _, choice, names = _export_request()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return send_file(io.BytesIO(build_csv(results, choice, names)), mimetype="text/csv", as_attachment=True,
                     download_name="k1_export.csv", max_age=0)


@app.route("/print")
def print_sheets():
    """A review sheet for each K-1, to print from the browser."""
    try:
        results, _, choice, names = _export_request()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    as_read = [_dict_to_result({**d, "fields": d.get("as_read", d["fields"])}).fields
               for d in _get_session()["results"].values()]
    return render_template("print.html", sheets=review_sheets(results, as_read, choice, names),
                           today=datetime.date.today().isoformat())


def _find_free_port(preferred: int = 5000) -> int:
    """Return `preferred` if free, else let the OS assign an ephemeral port."""
    import socket
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("no free port available")


if __name__ == "__main__":
    port = _find_free_port(5000)
    url = f"http://127.0.0.1:{port}"
    print(f"K-1 Extractor starting at {url}")
    print(f"Version {VERSION}")
    print("Your browser will open automatically. Close this window to stop the app.")
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    # Also clears the PDFs an earlier run left behind if it was cut short.
    client_files.start_run(own_temp=True)
    # use_reloader=False: the reloader re-execs sys.executable, which doesn't work
    # inside a PyInstaller onefile bundle and isn't needed for a packaged app anyway.
    try:
        app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False)
    finally:
        client_files.end_run()
