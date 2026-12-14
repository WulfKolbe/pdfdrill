"""T-0195: our lines.json states, per page, the affine from its pixels to the canonical frame
(drillgroup contracts/frames.md §2: points, origin top-left of the displayed effective crop box).

pdf2mmd3 and glyphdrill4 declare it; pdfdrill's own reading - the board's "ours" - did not, so a
consumer joining the three had to know that ours is px250 of the CROP box. The fixture's crop box is
offset in the MediaBox, so an affine that ignored the crop (or a reading measured from the MediaBox)
puts the word 50 pt and 100 pt off.
"""
from __future__ import annotations

import pytest

from test_ocr_layer_lines_follow_the_stream import _pdf


def cropped_page(path):
    # MediaBox 600 x 800, CropBox [50 100 550 700]: canonical origin = user (50, 700)
    content = b"BT /F1 12 Tf 100 600 Td (Frame) Tj ET"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /CropBox [50 100 550 700] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>"]
    path.write_bytes(_pdf(objs))
    return path


def test_every_page_declares_its_affine_to_the_canonical_frame(tmp_path):
    pytest.importorskip("pdfdrill_pdfminer")
    from pdfdrill import commands as C
    _pages, data = C._glyph_reading(cropped_page(tmp_path / "c.pdf"), "born")
    pg = data["pages"][0]
    k = pg["px_per_pt"]
    assert k == pytest.approx(250 / 72, rel=1e-6)
    a, b, c, d, e, f = pg["to_canonical"]
    assert (a, b, c, d, e, f) == pytest.approx((72 / 250, 0, 0, 72 / 250, 0, 0), abs=1e-9)
    # the word: user x 100 -> canonical 50; baseline user y 600 -> canonical 100 (Courier 12 pt:
    # ascender above, the box's bottom near the baseline)
    line = next(l for l in pg["lines"] if "Frame" in l["text"])
    xs = [p["x"] for p in line["cnt"]] if line.get("cnt") and isinstance(line["cnt"][0], dict) \
        else [p[0] for p in line["cnt"]]
    ys = [p["y"] for p in line["cnt"]] if line.get("cnt") and isinstance(line["cnt"][0], dict) \
        else [p[1] for p in line["cnt"]]
    x0, y1 = a * min(xs) + e, d * max(ys) + f
    assert x0 == pytest.approx(50, abs=1.0)
    assert 96 <= y1 <= 104
    # the page size in canonical points is the crop box's
    assert a * pg["page_width"] == pytest.approx(500, abs=0.5)
    assert d * pg["page_height"] == pytest.approx(600, abs=0.5)
