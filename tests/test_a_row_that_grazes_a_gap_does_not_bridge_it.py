r"""A label beside a line is not part of it because a third row grazes the gap.

The band sweep joins two rows on one baseline across up to five ems when a
third row stands IN the gap: a superscript set over `\mathfrak{D}` that runs on
to `T(z)` bridges 45.9 of their 46.4 pt. The test asked only that the third row
reach past the left half's end. In a figure that is almost always true. Every
box holds lines of different lengths, so the line above any short line
overhangs it. On a figure page, a box's line `When was ... born?` took the
arrow label `Select`, 48 pt to the right and outside the box, because the box's
line above reached 10 pt into the gap. The judge measured 5 -> 67 glyph
findings on that page.

Between two prose rows the fillers, TOGETHER, must now leave at most one em
of the gap open. Where either side carries maths, a grazing row still counts,
so a display keeps its equation number and a matrix its closing period. A
short label hanging left of a block whose other lines start where the right
half starts is joined to it, as a bibliography sets `[AB21]`.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import docmodel_six as dm


def _pdf(ops: str) -> bytes:
    body = ops.encode()
    objs = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]"
        b"/Resources<</Font<</F1 5 0 R>>>>/Contents 4 0 R>>",
        b"<</Length %d>>stream\n" % len(body) + body + b"\nendstream",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold>>",
    ]
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    return bytes(out)


def _text(size: float, x: float, y: float, s: str) -> str:
    return "BT /F1 %g Tf %g %g Td (%s) Tj ET\n" % (size, x, y, s)


# The body sets the page's type size at 10 pt: the sweep's reach (five of
# it) and its one-em allowance are measured in it.
_BODY = "".join(_text(10, 72, 700 - 14 * i,
                      "The inference pipeline handles the memory bank in three stages here")
                for i in range(12))
# A box of two 5 pt lines (the upper is the longer) and, on the lower one's
# baseline but 48 pt right of its end, a 4 pt arrow label.
_FIGURE = (_text(5, 200, 430, "Retrieved documents one two three")
           + _text(5, 200, 424, "When was the father born today?")
           + _text(4, 326, 425.0, "Select"))


def _lines(tmp_path):
    p = tmp_path / "fig.pdf"
    p.write_bytes(_pdf(_BODY + _FIGURE))
    out = dm.to_lines_json(dm.build(str(p)))
    return [" ".join(l["text"].split()) for pg in out["pages"] for l in pg["lines"]
            if l.get("text")]


def test_the_layout_is_the_one_described(tmp_path):
    import pdfplumber
    p = tmp_path / "fig.pdf"
    p.write_bytes(_pdf(_BODY + _FIGURE))
    words = pdfplumber.open(str(p)).pages[0].extract_words()
    upper = max(w["x1"] for w in words if 357 < w["top"] < 359)
    lower = max(w["x1"] for w in words if 363 < w["top"] < 365 and w["text"] != "Select")
    label = min(w["x0"] for w in words if w["text"] == "Select")
    # the line above overhangs the lower line, but stops far short of the label
    assert lower < upper < label - 10.0, (lower, upper, label)
    assert label - lower > 3.0 * 10, "the gap must exceed the no-filler reach"


def test_the_arrow_label_is_its_own_line(tmp_path):
    lines = _lines(tmp_path)
    assert not [l for l in lines if "Select" in l and "born" in l], lines
    assert any("Select" in l and "today" not in l for l in lines), lines


# A bibliography's hanging label: the entry body starts at an indent that its
# next line shares; the label hangs out to the left, 27 pt from the body.
_BIB = (_text(10, 72, 500, "[AB21]")
        + _text(10, 137, 500, "Ann Author and Bob Builder. A title of a paper about things.")
        + _text(10, 137, 486, "In Proceedings of a Conference, pages 1-10, 2021."))


def test_a_hanging_label_stays_with_its_entry(tmp_path):
    p = tmp_path / "bib.pdf"
    p.write_bytes(_pdf(_BODY + _BIB))
    out = dm.to_lines_json(dm.build(str(p)))
    lines = [" ".join(l["text"].split()) for pg in out["pages"] for l in pg["lines"]
             if l.get("text")]
    assert any("[AB21] Ann Author" in l for l in lines), lines
