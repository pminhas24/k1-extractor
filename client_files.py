"""Where uploaded PDFs live while they are read, and how they go away again.

Each run of the app has one folder in the system's temp folder. It holds a marker
file that the run keeps locked. The operating system drops that lock when the app
ends in any way, also when its window is closed and no exit code runs. So at the
next start, a folder with our marker and no lock is a leftover and is deleted. A
folder without our marker, or locked by another copy of the app, is left alone.
"""
import gc
import os
import shutil
import tempfile
import threading
import time

PREFIX = "k1-extractor-"
MARKER = "k1-extractor.lock"
MARKER_TEXT = "Temporary files of K-1 Extractor. Deleted when the app closes or next starts.\n"
_LOCK_AT = 4096      # past the text: Windows also blocks reading of locked bytes

_guard = threading.RLock()
_folder = None       # this run's folder
_marker = None       # its marker, open and locked
_own_temp = False
_not_deleted = set()     # folders something still had open; tried again later


def _lock(f) -> bool:
    """Lock the marker for as long as f stays open. False when another app holds it."""
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(_LOCK_AT)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _is_plain_folder(path: str) -> bool:
    """A real folder, not a link or junction to one somewhere else."""
    return (os.path.isdir(path) and not os.path.islink(path)
            and os.path.normcase(os.path.realpath(path))
            == os.path.normcase(os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))))


def _empty_and_remove(folder: str, marker) -> None:
    """Delete a run's folder. The marker goes last: if a file can't be deleted
    now, the folder is still known as ours at the next start."""
    for entry in list(os.scandir(folder)):
        if entry.name == MARKER:
            continue
        if _is_plain_folder(entry.path):
            shutil.rmtree(entry.path, ignore_errors=True)
        else:
            try:
                os.remove(entry.path)
            except OSError:
                pass
    only_marker = os.listdir(folder) == [MARKER]
    marker.close()
    if only_marker:
        shutil.rmtree(folder, ignore_errors=True)


def _delete_leftovers(root: str) -> None:
    for name in os.listdir(root):
        folder = os.path.join(root, name)
        marker_path = os.path.join(folder, MARKER)
        try:
            if not (name.startswith(PREFIX) and _is_plain_folder(folder)
                    and os.path.isfile(marker_path) and not os.path.islink(marker_path)):
                continue
            with open(marker_path, "r+", encoding="utf-8", newline="") as marker:
                if marker.read(len(MARKER_TEXT) + 1) == MARKER_TEXT and _lock(marker):
                    _empty_and_remove(folder, marker)
        except (OSError, ValueError):
            continue      # not readable, so not provably ours


def start_run(own_temp: bool = False) -> str:
    """Delete what earlier runs left behind and make this run's folder.

    own_temp: also send every other temp file of this program there (openpyxl
    writes each sheet, client values included, to one before zipping it)."""
    global _folder, _marker, _own_temp
    with _guard:
        if _folder is None:
            root = tempfile.gettempdir()
            _delete_leftovers(root)
            folder = tempfile.mkdtemp(prefix=PREFIX, dir=root)
            marker = open(os.path.join(folder, MARKER), "w+", encoding="utf-8", newline="")
            _lock(marker)
            # The text comes after the lock, so another copy of the app starting
            # right now never sees a finished marker that isn't locked.
            marker.seek(0)
            marker.write(MARKER_TEXT)
            marker.flush()
            _folder, _marker = folder, marker
        if own_temp:
            tempfile.tempdir, _own_temp = _folder, True
        return _folder


def run_folder() -> str:
    return _folder


def end_run() -> None:
    """Delete this run's folder. Only a courtesy: the next start does it otherwise."""
    global _folder, _marker, _own_temp
    with _guard:
        if _folder is None:
            return
        folder, marker = _folder, _marker
        if _own_temp:
            tempfile.tempdir = os.path.dirname(folder)
        _folder, _marker, _own_temp = None, None, False
        _not_deleted.clear()
        try:
            _empty_and_remove(folder, marker)
        except OSError:
            marker.close()


def new_folder() -> str:
    """An empty folder for one uploaded PDF."""
    with _guard:
        for folder in list(_not_deleted):
            delete_folder(folder, wait=0)
        return tempfile.mkdtemp(prefix="upload-", dir=start_run())


def delete_folder(folder: str, wait: float = 2.0) -> bool:
    """Delete one PDF's folder. Something can still have the file open for a moment
    (a virus scanner, a PDF that failed to open), so this keeps trying for `wait`
    seconds. If it still can't, every later upload and the next start try again."""
    end = time.monotonic() + wait
    while True:
        shutil.rmtree(folder, ignore_errors=True)
        if not os.path.exists(folder):
            _not_deleted.discard(folder)
            return True
        if time.monotonic() >= end:
            _not_deleted.add(folder)
            return False
        gc.collect()      # closes files that only a finished error still refers to
        time.sleep(0.05)
