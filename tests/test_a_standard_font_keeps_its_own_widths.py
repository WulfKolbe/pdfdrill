r"""A font with a standard-14 name keeps its own /Widths (PDF 32000-1 9.6.2.1; lib:58b03e9a7cdb p257).

The book draws its Greek from an embedded font named /Symbol: /Differences put /mu at code 181, its /Widths give
576, and every letter is shown through a slanted text matrix (`9.9626 0 1.6638 9.9626`). The reader took the
built-in Symbol metrics for the name, found no entry for the remapped code, and advanced mu by 0. Its box shrank to
the slant, 1.66 pt for 5.74, and the line read `D_{\mu\hspace{0.48em},z_{0}}` for the gap that was mu itself.
The document below has that font, its /ToUnicode (181 is U+03BC, which the built-in table does not hold: through
the glyph name alone `mu` is U+00B5, which it does) and that matrix, nothing else.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

pytest.importorskip("pdfdrill_pdfminer")
from pdfdrill_pdfminer.high_level import extract_pages  # noqa: E402
from pdfdrill_pdfminer.layout import LTChar  # noqa: E402


def _pdf(widths: bool) -> bytes:
    w = (b" /FirstChar 0 /LastChar 255 /Widths [" + b" ".join(b"576" if i == 181 else b"250" for i in range(256))
         + b"]") if widths else b""
    content = b"BT /F7 1 Tf 9.9626 0 1.6638 9.9626 82.2 506.43 Tm (\\265) Tj ET"
    cmap = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /U def"
            b" 1 begincodespacerange <00> <FF> endcodespacerange 1 beginbfchar <B5> <03BC> endbfchar"
            b" endcmap CMapName currentdict /CMap defineresource pop end end")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F7 5 0 R >> >>"
        b" /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Symbol"
        b" /Encoding << /Type /Encoding /Differences [181 /mu] >> /ToUnicode 6 0 R" + w + b" >>",
        b"<< /Length %d >>\nstream\n" % len(cmap) + cmap + b"\nendstream",
    ]
    out, offs = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % n + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)


def _mu(tmp_path, widths):
    f = tmp_path / "mu.pdf"
    f.write_bytes(_pdf(widths))
    def walk(o):
        if isinstance(o, LTChar):
            yield o
        elif hasattr(o, "__iter__"):
            for c in o:
                yield from walk(c)
    return [c for p in extract_pages(str(f)) for c in walk(p)][0]


def test_the_fonts_own_width_holds(tmp_path):
    c = _mu(tmp_path, widths=True)
    assert c.adv == pytest.approx(0.576)
    assert c.x1 - c.x0 == pytest.approx(0.576 * 9.9626 + 1.6638, abs=0.01)


def test_without_widths_the_builtin_metrics_answer(tmp_path):
    c = _mu(tmp_path, widths=False)
    assert c.x1 - c.x0 < 2.0
