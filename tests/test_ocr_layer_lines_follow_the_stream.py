"""An invisible OCR layer's lines are its stream's lines, and the reading says it is OCR.

The Internet Archive writes each OCR line on the scan's skew: one text object,
words stepping up a few tenths of a point, about 3 pt over a 10.8 pt pitch.
Grouped by baseline, the line was cut where it drifts past the next one
("free p" / "roduct", zbMATH 71_1 p20, T-0194). Built here: three such lines,
`3 Tr`, no library data.
"""
from __future__ import annotations

import json
import re

import pytest

WORDS = "an important subgroup of the unrestricted free product introduced and studied in".split()


def _pdf(objects: list[bytes]) -> bytes:
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objects, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, x)
    return bytes(out)


def skewed_ocr_page(path, lines=3):
    ops = []
    for n in range(lines):
        y = 600 - n * 10.8
        ops.append(b"BT 3 Tr 1 0.008 -0.008 1 30 %.2f Tm /F1 9 Tf" % y)
        for i, w in enumerate(WORDS):
            if i:
                # past the word before and its space (Courier 9 pt: 5.4 pt a letter), and
                # up 0.3 pt: the skew, 3 pt over the line against a 10.8 pt pitch
                ops.append(b"%.3f %.3f Td" % (5.4 * (len(WORDS[i - 1]) + 1), 0.30))
            ops.append(b"(%s ) Tj" % w.encode())
        ops.append(b"ET")
    content = b"\n".join(ops)
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 640 640] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>"]
    path.write_bytes(_pdf(objs))
    return path


def test_a_skewed_invisible_line_is_read_whole_and_marked_as_ocr(tmp_path):
    pytest.importorskip("pdfminer")
    from pdfdrill import commands as C
    pdf = skewed_ocr_page(tmp_path / "ocr.pdf")
    # the mark comes with the reading itself: inspect reaches the reader through
    # the born-digital default, not through glyphlines (zbMATH 71_1 acceptance)
    pages, data = C._glyph_reading(pdf, "ocr")
    texts = [l["text"] for p in data["pages"] for l in p["lines"]
             if l["type"] != "column" and l["text"].strip()]
    words = [[w for w in re.findall(r"[a-z]+", t) if w not in ("texttt", "textsf")] for t in texts]
    assert words == [WORDS] * 3, texts
    assert data["text_layer"]["kind"] == "ocr_underlay" and data["text_layer"]["pages"] == [1]
    assert data["pages"][0]["text_layer"] == "ocr_underlay"
    # before `pages`, so the first kilobytes of the file carry it
    s = json.dumps(data)
    assert s.index('"text_layer"') < s.index('"pages"')
    p = tmp_path / "x.lines.json"
    p.write_text(s)
    assert C._lines_text_layer(p)["kind"] == "ocr_underlay"
    assert "OCR UNDERLAY" in C._underlay_sentence(data["text_layer"])


def test_a_born_page_carries_no_mark(tmp_path):
    from pdfdrill import commands as C
    assert C._underlay_sentence(None) == ""
    assert C._mark_ocr_underlay(tmp_path / "x.pdf", [], {"pages": []}) == {"pages": []}
