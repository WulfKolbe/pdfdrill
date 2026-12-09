"""An Internet Archive scan volume routes as a scan, not as born-digital text.

Each IA page is mixed raster content: a JPX background, a JPX foreground whose
soft mask is the 1-bit text ink, and an invisible OCR layer in GlyphLessFont.
`pdfimages -list` over all 240 pages of zbMATH vol. 71 took 99 s, past the
probe's 60 s, so the image list came back empty and `route` called the OCR
layer the PDF's own text ("born-digital ... free and exact"). The scan test
now lists a sample of pages. The fixture is built here (no library data): 14
such pages, JPX + JPX, a Flate 1-bit mask (no JBIG2 encoder is installed) and
`3 Tr` text in a font named GlyphLessFont.
"""
from __future__ import annotations

import io
import shutil
import subprocess
import zlib

import pytest

from pdfdrill import font_image_layers, ocr_router as R

pytestmark = pytest.mark.skipif(not shutil.which("pdfimages"), reason="poppler not installed")


def _jpx(w, h, colour) -> bytes:
    Image = pytest.importorskip("PIL.Image")
    from PIL import features
    if not features.check("jpg_2000"):
        pytest.skip("Pillow without OpenJPEG")
    buf = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(buf, "JPEG2000")
    return buf.getvalue()


def _pdf(objects: list[bytes]) -> bytes:
    out, offs = bytearray(b"%PDF-1.5\n"), []
    for i, o in enumerate(objects, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, x)
    return bytes(out)


def _stream(d: bytes, data: bytes) -> bytes:
    return b"<< " + d + b" /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"


def ia_volume(path, pages=14, w=400, h=640):
    """pages of 288 x 461 pt (w x h px at 100 ppi): JPX bg, JPX fg with a 1-bit mask, Tr 3 OCR"""
    bg, fg = _jpx(w // 3, h // 3, (200, 190, 170)), _jpx(w, h, (20, 20, 20))
    row = bytes([0x0F] * ((w + 7) // 8))
    mask = zlib.compress(row * h)
    W, H = w * 72 / 100, h * 72 / 100
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /GlyphLessFont /Encoding /WinAnsiEncoding >>"]
    kids = []
    for _ in range(pages):
        n = len(objs)
        content = (b"q %.2f 0 0 %.2f 0 0 cm /Bg Do Q q %.2f 0 0 %.2f 0 0 cm /Fg Do Q "
                   b"BT 3 Tr /F1 10 Tf 20 400 Td (Stolt, Bengt: Uber eine besondere Halbgruppe.) Tj ET"
                   % (W, H, W, H))
        objs += [
            _stream(b"/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB "
                    b"/BitsPerComponent 8 /Filter /JPXDecode" % (w // 3, h // 3), bg),
            _stream(b"/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray "
                    b"/BitsPerComponent 1 /Filter /FlateDecode" % (w, h), mask),
            _stream(b"/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB "
                    b"/BitsPerComponent 8 /Filter /JPXDecode /SMask %d 0 R" % (w, h, n + 2), fg),
            _stream(b"", content),
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R "
            b"/Resources << /Font << /F1 3 0 R >> /XObject << /Bg %d 0 R /Fg %d 0 R >> >> >>"
            % (W, H, n + 4, n + 1, n + 3)]
        kids.append(n + 5)
    objs[1] = (b"<< /Type /Pages /Count %d /Kids [" % pages
               + b" ".join(b"%d 0 R" % k for k in kids) + b"] >>")
    path.write_bytes(_pdf(objs))
    return path


def test_an_ia_volume_is_a_scan_and_its_layer_is_ocr(tmp_path):
    pdf = ia_volume(tmp_path / "vol.pdf")
    assert R.scanned_images_for(pdf, 14) is True
    info = R.ocr_layer_for(pdf, scan_pages=R.scan_pages_for(pdf, 14), page_count=14,
                           font_names=R.font_names_for(pdf), scanned=True)
    assert info["ocr_layer"] and info["glyphless_font"]
    d = R.choose_route(text_layer=True, needs_ocr=False, page_count=14, scanned_images=True,
                       arxiv_source=False, keys=frozenset(), detector=True, ink=True,
                       local_reader=False)
    assert d.lane != "born_digital" and d.underlay


def test_the_scan_test_lists_a_page_sample_not_the_whole_volume(tmp_path, monkeypatch):
    """the whole-document listing is what timed out; every call is now page-bounded"""
    pdf = ia_volume(tmp_path / "vol.pdf")
    calls, real = [], font_image_layers.fetch_pdfimages_list

    def spy(p, first=None, last=None):
        calls.append((first, last))
        return real(p, first=first, last=last)
    monkeypatch.setattr(font_image_layers, "fetch_pdfimages_list", spy)
    monkeypatch.setattr(R, "_IMAGE_SAMPLE_PAGES", 5)
    assert R.scanned_images_for(pdf, 14) is True
    assert calls and all(f and f == l for f, l in calls) and len(calls) == 5
    assert R.image_sample_pages(14)[0] == 1 and R.image_sample_pages(14)[-1] == 14


def test_a_born_page_with_a_hidden_label_stays_born_digital(tmp_path):
    """an embedded Type 1 font, visible text, and one invisible (3 Tr) label: no page image"""
    if not shutil.which("pdflatex"):
        pytest.skip("pdflatex not installed")
    (tmp_path / "b.tex").write_text(
        "\\documentclass{article}\\begin{document}Ordinary born-digital text, set by TeX.\n\n"
        "\\pdfliteral{3 Tr}hidden label\\pdfliteral{0 Tr}\n\nMore visible text.\\end{document}\n")
    subprocess.run(["pdflatex", "-interaction=nonstopmode", "b.tex"], cwd=tmp_path,
                   capture_output=True, timeout=120)
    pdf = tmp_path / "b.pdf"
    assert pdf.exists()
    assert R.scanned_images_for(pdf, 1) is False
    d = R.choose_route(text_layer=True, needs_ocr=False, page_count=1, scanned_images=False,
                       arxiv_source=False, keys=frozenset(), detector=True, ink=True,
                       local_reader=False)
    assert d.lane == "born_digital"
