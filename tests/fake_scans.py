"""Fake scanned PDFs, standard library only: a page that is a picture, with or
without a little text on top. All data is made up."""
from tests.pdfs.generate_fixtures import PAGE_H, PAGE_W, _page_stream


def pdf(pages, first=b"") -> bytes:
    """pages: (lines, picture, extra) each. first: operators before each page's text,
    such as b"3 Tr" for invisible text. picture: (x, y, width, height) in PDF points or None.
    extra: raw content-stream operators."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               ("<< /Type /Pages /Kids [" + " ".join(f"{5 + 2 * i} 0 R" for i in range(len(pages)))
                + f"] /Count {len(pages)} >>").encode(),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Type /XObject /Subtype /Image /Width 2 /Height 2 /ColorSpace /DeviceGray"
               b" /BitsPerComponent 8 /Length 4 >>\nstream\n\xf0\xf1\xf2\xf3\nendstream"]
    for i, (lines, picture, extra) in enumerate(pages):
        stream = b""
        if picture:
            x, y, w, h = picture
            stream += f"q {w} 0 0 {h} {x} {y} cm /Im1 Do Q\n".encode()
        stream += first + b"\n" + _page_stream(lines) + b"\n" + extra + b"\n"
        objects.append((f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] /Resources "
                        f"<< /Font << /F1 3 0 R >> /XObject << /Im1 4 0 R >> >> /Contents {6 + 2 * i} 0 R >>").encode())
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream")
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode()
    return bytes(out)


FULL_PAGE = (0, 0, PAGE_W, PAGE_H)
SCAN = ([], FULL_PAGE, b"")
BLANK = ([], None, b"")
