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
    pytest.importorskip("pdfdrill_pdfminer")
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



#: lib:025f p153 as the reader saw it (stream, text, x0, bottom, top, size): OCR word
#: sizes fitted to their widths, a raised 2, a tiny ], then the line goes on;
#: then the first glyphs of the next line, 10.8 pt lower.
P153 = [(676, "number", 144.3, 47.3, 56.5, 9.21), (682, "[i.e.,", 181.5, 46.4, 51.1, 4.76),
        (688, "in", 202.9, 47.9, 54.6, 6.68), (690, "1,", 215.5, 46.5, 51.8, 5.29),
        (692, ",", 231.6, 46.9, 49.5, 2.59), (693, "x", 237.3, 47.9, 55.9, 7.98),
        (694, "2", 242.5, 51.6, 56.0, 4.39), (695, "]", 245.4, 47.0, 50.4, 3.39),
        (696, "three", 251.4, 47.9, 55.2, 7.30), (720, "taken", 37.8, 37.1, 44.4, 7.30)]


def _glyphs(rows):
    from types import SimpleNamespace as G
    out = []
    for stream, word, x0, y0, y1, size in rows:
        w = (y1 - y0) * 0.6
        for k, ch in enumerate(word):
            out.append(G(stream=stream * 10 + k, text=ch, size=size,
                         rect=(x0 + k * w, y0, x0 + (k + 1) * w, y1)))
    return out


def test_a_superscript_in_an_ocr_line_stays_in_its_line():
    """Neither the pair's size (cut after the 2 and before the ]) nor the
    line's median top (six 4.8 pt glyphs of "[i.e.," held it under the 2's
    bottom) may decide; the next line still starts a new group."""
    from pdfreader import docmodel_six as D
    groups = D._group_by_stream(_glyphs(P153))
    texts = ["".join(g.text for g in grp) for grp in groups]
    assert texts == ["number[i.e.,in1,,x2]three", "taken"], texts
