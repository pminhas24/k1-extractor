import io
import os
import shutil
import uuid
import tempfile
import threading
import webbrowser

from flask import (
    Flask, request, jsonify, session, send_file, render_template
)
from werkzeug.utils import secure_filename
from extractor.orchestrator import extract_all_k1s
from extractor.models import FieldValue, MultiCodeField
from excel.workbook_builder import build_workbook

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET", os.urandom(24))

# In-memory session store keyed by session UUID.
_sessions: dict = {}


def _cleanup_uploads(data: dict) -> None:
    for upload in data.get("uploads", {}).values():
        shutil.rmtree(os.path.dirname(upload["path"]), ignore_errors=True)


def _get_session() -> dict:
    sid = session.get("id")
    if not sid or sid not in _sessions:
        sid = str(uuid.uuid4())
        session["id"] = sid
        _sessions[sid] = {"uploads": {}, "results": {}, "corrections": {}, "status": {}}
    return _sessions[sid]


def _result_to_dict(result) -> dict:
    """Serialize an ExtractionResult to a plain dict for JSON responses."""
    fields = {}
    for key, fv in result.fields.items():
        if isinstance(fv, list):
            fields[key] = [
                {"code": mc.code, "value": mc.value, "confidence": mc.confidence, "corrected": False}
                for mc in fv
            ]
        else:
            fields[key] = {
                "value": fv.value,
                "confidence": fv.confidence,
                "corrected": fv.corrected,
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
    }


def _dict_to_result(d: dict):
    """Reconstruct an ExtractionResult-like object from a serialized dict for workbook building."""
    from extractor.models import ExtractionResult
    fields = {}
    for key, fv in d["fields"].items():
        if isinstance(fv, list):
            fields[key] = [
                MultiCodeField(code=mc["code"], value=mc["value"], confidence=mc["confidence"])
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
        pages_used=[],
        fields=fields,
        warnings=d["warnings"],
        errors=d["errors"],
    )


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/reset", methods=["POST"])
def reset():
    data = _get_session()
    _cleanup_uploads(data)
    data["uploads"] = {}
    data["results"] = {}
    data["status"] = {}
    data["corrections"] = {}
    return jsonify({"ok": True})


@app.route("/upload", methods=["POST"])
def upload():
    data = _get_session()
    _cleanup_uploads(data)
    file_ids = []
    for f in request.files.getlist("files"):
        fid = str(uuid.uuid4())
        tmp_dir = tempfile.mkdtemp()
        safe_name = secure_filename(f.filename) or "upload.pdf"
        path = os.path.join(tmp_dir, safe_name)
        f.save(path)
        data["uploads"][fid] = {"path": path, "name": safe_name}
        data["status"][fid] = "pending"
        file_ids.append(fid)
    return jsonify({"file_ids": file_ids})


@app.route("/extract", methods=["POST"])
def extract():
    data = _get_session()
    if not request.json:
        return jsonify({"error": "JSON body required"}), 400
    file_ids = request.json.get("file_ids", [])

    def _run():
        for fid in file_ids:
            upload_info = data["uploads"].get(fid)
            if not upload_info:
                continue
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
                for rid, result in zip(result_ids, results):
                    data["results"][rid] = _result_to_dict(result)
                if any(r.errors for r in results):
                    data["status"][fid] = "error"
                elif any(r.warnings for r in results):
                    data["status"][fid] = "warning"
                else:
                    data["status"][fid] = "done"
            except Exception as exc:
                data["status"][fid] = "error"
                data["results"][fid] = {
                    "source_file": upload_info["name"],
                    "partner_name": "", "partner_ein": "",
                    "partnership_name": "", "partnership_ein": "",
                    "tax_year": "unknown", "vendor": "unknown",
                    "fields": {}, "warnings": [],
                    "errors": [str(exc)],
                }

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return jsonify({"ok": True})


@app.route("/status")
def status():
    data = _get_session()
    return jsonify(data["status"])


@app.route("/preview")
def preview():
    data = _get_session()
    return jsonify([
        {**result, "file_id": fid} for fid, result in data["results"].items()
    ])


@app.route("/edit", methods=["POST"])
def edit():
    data = _get_session()
    body = request.json
    if not body:
        return jsonify({"error": "JSON body required"}), 400
    fid = body["file_id"]
    field_key = body["field_key"]
    new_value = body["value"]

    result = data["results"].get(fid)
    if not result or field_key not in result["fields"]:
        return jsonify({"error": "unknown file_id or field_key"}), 404

    fv = result["fields"][field_key]
    if isinstance(fv, list):
        code = body.get("code")
        if not code:
            return jsonify({"error": f"'{field_key}' is a multi-code field; 'code' is required"}), 400
        for mc in fv:
            if mc["code"] == code:
                mc["value"] = new_value
                mc["corrected"] = True
                break
        else:
            fv.append({"code": code, "value": new_value, "confidence": "high", "corrected": True})
    else:
        fv["value"] = new_value
        fv["corrected"] = True

    return jsonify({"ok": True})


@app.route("/export")
def export():
    data = _get_session()
    results = [_dict_to_result(d) for d in data["results"].values()]
    wb = build_workbook(results)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    return send_file(
        buf,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name="k1_export.xlsx",
    )


if __name__ == "__main__":
    threading.Timer(1.0, lambda: webbrowser.open("http://localhost:5000")).start()
    app.run(port=5000, debug=False)
