"""The Upload screen: which files make it into the list, and what the user is told."""
import pytest

from tests.js_app import k1, needs_node, run_app, value


def _choose(*picks, then=()):
    return run_app(start=False, steps=[["choose", files] for files in picks] + list(then))


def _files(*names):
    return [{"name": n} for n in names]


@needs_node
def test_pdf_extension_is_matched_in_any_case():
    out = _choose(_files("a.pdf", "SCAN.PDF", "Mixed.Pdf", "notes.txt"))
    assert [row.split()[0] for row in out["fileList"]] == ["a.pdf", "SCAN.PDF", "Mixed.Pdf"]
    assert out["messages"]["upload-note"] == "Skipped 1 file that isn't a PDF."


@needs_node
def test_each_file_shows_its_size():
    out = _choose([{"name": "a.pdf", "size": 2048}, {"name": "b.pdf", "size": 3_500_000}, {"name": "c.pdf", "size": 10}])
    assert out["fileList"] == ["a.pdf 2 KB Remove", "b.pdf 3.3 MB Remove", "c.pdf 1 KB Remove"]


@needs_node
def test_the_same_file_chosen_twice_is_listed_once():
    out = _choose(_files("a.pdf", "b.pdf"), _files("a.pdf", "c.pdf"))
    assert [row.split()[0] for row in out["fileList"]] == ["a.pdf", "b.pdf", "c.pdf"]
    assert out["messages"]["upload-note"] == "Skipped 1 file already in the list."


@needs_node
def test_different_files_that_share_a_name_are_both_kept():
    """Two partnerships' K-1s are often both called K1.pdf, in different folders."""
    out = _choose([{"name": "K1.pdf", "size": 2048}, {"name": "K1.pdf", "size": 4096}])
    assert len(out["fileList"]) == 2


@needs_node
def test_a_file_can_be_removed():
    out = _choose(_files("a.pdf", "b.pdf", "c.pdf"), then=[["remove", 1]])
    assert [row.split()[0] for row in out["fileList"]] == ["a.pdf", "c.pdf"]


@needs_node
def test_the_drop_area_opens_the_file_picker():
    assert _choose(then=[["click", "drop-zone"]])["pickerClicks"] == 1


@needs_node
def test_files_can_be_dropped():
    out = _choose(then=[["drop", _files("a.pdf")]])
    assert out["fileList"] == ["a.pdf 2 KB Remove"]


@needs_node
def test_review_opens_by_itself_when_reading_finishes():
    out = run_app(preview=[k1(fields={"box_1": value("45,230")})])
    assert (out["screen"], out["step"]) == ("review", ["step-review"])


@needs_node
@pytest.mark.parametrize("url", ["/reset", "/upload", "/extract", "/status", "/preview"])
@pytest.mark.parametrize("failure, message", [
    ("offline", "The app isn't responding. Check that its window is still open, then try again."),
    (500, "Something went wrong while reading the PDFs. Please try again."),
])
def test_a_failure_is_explained_and_the_files_stay_listed(url, failure, message):
    out = run_app(preview=[k1()], files=["a.pdf"], failing={url: failure})
    assert out["screen"] == "upload"
    assert out["messages"]["upload-error"] == message
    assert out["fileList"] == ["a.pdf 2 KB Remove"]


@needs_node
def test_when_no_file_can_be_read_the_upload_screen_says_why():
    out = run_app(files=["scan.pdf"], preview=[k1(problems=["No K-1 was found in this PDF."])])
    assert out["screen"] == "upload"
    assert out["messages"]["upload-error"] == "scan.pdf: No K-1 was found in this PDF."


@needs_node
def test_one_unreadable_file_does_not_stop_the_others():
    out = run_app(files=["scan.pdf", "good.pdf"], preview=[
        k1("f1", partner_name="", partnership_name="", problems=["No K-1 was found in this PDF."]), k1("f2")])
    assert out["screen"] == "review"
    assert out["messages"]["review-alert"] == "1 K-1 could not be read: scan.pdf"
    assert "Could not be read" in out["list"][0]["text"]
    assert "No K-1 was found in this PDF." in out["detailText"]


@needs_node
def test_starting_over_empties_the_list():
    out = run_app(preview=[k1()], steps=[["click", "btn-to-export"], ["click", "btn-start-over"]])
    assert (out["screen"], out["fileList"]) == ("upload", [])
