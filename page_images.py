"""Pictures of the K-1 pages for the Review screen. They live in memory only.

Each PDF is drawn once, just before its temporary copy is deleted. Nothing here is
ever written to disk, and "Start over" or reading other files drops all of it.

The limit: 200 MB of pictures for the whole app. A page of text takes about 0.1 MB,
so 100 K-1s with a few attachment pages each stay far below it. Attachments stop
being kept at 150 MB, so that a long statement can't crowd out the K-1s themselves.
"""
import io
import threading

LIMIT = 200 * 1024 * 1024
ATTACHMENT_LIMIT = 150 * 1024 * 1024
SCALE = 2.0                  # 144 dots per inch: small print stays readable when zoomed in
LONGEST_SIDE = 2400          # pixels, so a poster-sized page can't use up the memory
_LARGE_PNG = 400 * 1024      # past this it is a photo or a scan, which JPEG stores better

NO_ROOM = "This page isn't shown: the app keeps at most 200 MB of page pictures. Open the PDF itself."
NOT_DRAWN = "This page could not be drawn. Open the PDF itself."

# PDFium must not be used by two threads at once, also not for two different files.
_pdfium = threading.Lock()


class PageImages:
    """All page pictures of the running app, by owner (a browser session) and PDF."""

    def __init__(self, limit: int = LIMIT, attachment_limit: int = ATTACHMENT_LIMIT):
        self.limit, self.attachment_limit = limit, attachment_limit
        self.size = 0
        self._pages = {}         # (owner, file id, page number) -> (mimetype, bytes)
        self._lock = threading.Lock()

    def add(self, owner, file_id: str, number: int, picture: tuple, is_form: bool) -> bool:
        """Keep one page, unless that would go over the limit."""
        with self._lock:
            size = len(picture[1])
            if self.size + size > (self.limit if is_form else self.attachment_limit):
                return False
            self._remove((owner, file_id, number))
            self._pages[(owner, file_id, number)] = picture
            self.size += size
            return True

    def get(self, owner, file_id: str, number: int):
        return self._pages.get((owner, file_id, number))

    def _remove(self, key) -> None:
        picture = self._pages.pop(key, None)
        if picture:
            self.size -= len(picture[1])

    def drop(self, owner, file_id: str = None) -> None:
        """Forget one PDF's pages, or all pages of this owner."""
        with self._lock:
            for key in [k for k in self._pages if k[0] == owner and file_id in (None, k[1])]:
                self._remove(key)


def _encoded(image) -> tuple:
    buffer = io.BytesIO()
    image.quantize(16).save(buffer, format="PNG")
    if buffer.tell() > _LARGE_PNG:
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=70)
        return "image/jpeg", buffer.getvalue()
    return "image/png", buffer.getvalue()


def _same_as_extractor(page, read) -> bool:
    """Do positions read by the extractor (from read, pdfplumber's page) fit the drawn page?
    Not when the page is turned, when only part of it is shown, or when its corner isn't
    at 0, 0. pdfplumber also knows a page size that is set for the whole PDF; PDFium's own
    boxes leave that out."""
    shown = (0, 0, *page.get_size())
    return page.get_rotation() == 0 and not read.rotation and all(
        abs(float(a) - b) < 0.1 for box in (read.mediabox, read.cropbox) for a, b in zip(box, shown, strict=True))


def _pages_as_read(content: bytes) -> list:
    import pdfplumber
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            return list(pdf.pages)
    except Exception:
        return []


def draw(path: str, form_pages, keep) -> dict:
    """Draw a PDF's pages, K-1 pages first. keep(number, picture, is_form) stores one
    and returns False when there is no room.

    Returns {page number: {"width", "height", "exact", "problem"}}: the page's size in
    points, whether extractor positions fit the picture, and why there is none. Never
    raises: a page that can't be drawn must not cost the values read from it."""
    import pypdfium2
    form_pages, pages = set(form_pages), {}
    try:
        # From memory, so that no open file can keep the temporary copy alive.
        with open(path, "rb") as f:
            content = f.read()
        with _pdfium:
            pdf = pypdfium2.PdfDocument(content)
            try:
                pdf.init_forms()      # so values typed into form fields are drawn too
            except Exception:
                pass
            count = len(pdf)
    except Exception:
        return {}
    as_read = _pages_as_read(content)
    try:
        for number in sorted(range(1, count + 1), key=lambda n: (n not in form_pages, n)):
            info = pages[number] = {"width": 0, "height": 0, "exact": False, "problem": NOT_DRAWN}
            try:
                with _pdfium:         # page by page, so another session isn't kept waiting
                    page = pdf[number - 1]
                    width, height = page.get_size()
                    info.update(width=round(width, 1), height=round(height, 1),
                                exact=len(as_read) == count and _same_as_extractor(page, as_read[number - 1]))
                    scale = min(SCALE, LONGEST_SIDE / max(width, height))
                    bitmap = page.render(scale=scale, grayscale=True)
                    image = bitmap.to_pil().convert("L")      # a copy of its own
                    bitmap.close()
                    page.close()
                info["problem"] = "" if keep(number, _encoded(image), number in form_pages) else NO_ROOM
            except Exception:
                continue
    finally:
        with _pdfium:
            pdf.close()
    return pages
