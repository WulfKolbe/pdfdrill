r"""A footnote marker set against the word before it is a script with no base: `tagger ${}^{11}$`, not
`$\mathrm{tagger}^{11}$`. The raised marker alone, on the word's right, made the word maths (a VLDB paper's
page 10 in the board's development set: nine words, among them `software^7` and `Tuffy^10`). An exponent on a
name stays: `\mathrm{Ext}^{0}` (no footnote is numbered 0), and so does a name's index (`\mathrm{ad}_{e_4}`)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

texmap = pytest.importorskip("pdfreader.texmap")
dm = pytest.importorskip("pdfreader.docmodel_six")

# text, font, size, rect, baseline: the whole line, "Stanford NER tagger^11 to identify named entities. We as-"
_ROW = [
    ('S', "CMR9", 8.97, (316.81, 462.49, 321.93, 471.46), 464.23),
    ('t', "CMR9", 8.97, (321.93, 462.49, 325.51, 471.46), 464.23),
    ('a', "CMR9", 8.97, (325.51, 462.49, 330.12, 471.46), 464.23),
    ('n', "CMR9", 8.97, (330.12, 462.49, 335.24, 471.46), 464.23),
    ('f', "CMR9", 8.97, (335.24, 462.49, 338.06, 471.46), 464.23),
    ('o', "CMR9", 8.97, (338.06, 462.49, 342.66, 471.46), 464.23),
    ('r', "CMR9", 8.97, (342.66, 462.49, 346.27, 471.46), 464.23),
    ('d', "CMR9", 8.97, (346.27, 462.49, 351.39, 471.46), 464.23),
    ('N', "CMR9", 8.97, (354.96, 462.49, 361.87, 471.46), 464.23),
    ('E', "CMR9", 8.97, (361.87, 462.49, 368.15, 471.46), 464.23),
    ('R', "CMR9", 8.97, (368.15, 462.49, 374.93, 471.46), 464.23),
    ('t', "CMR9", 8.97, (378.51, 462.49, 382.10, 471.46), 464.23),
    ('a', "CMR9", 8.97, (382.10, 462.49, 386.71, 471.46), 464.23),
    ('g', "CMR9", 8.97, (386.71, 462.49, 391.31, 471.46), 464.23),
    ('g', "CMR9", 8.97, (391.31, 462.49, 395.92, 471.46), 464.23),
    ('e', "CMR9", 8.97, (395.92, 462.49, 400.02, 471.46), 464.23),
    ('r', "CMR9", 8.97, (400.02, 462.49, 403.63, 471.46), 464.23),
    ('1', "CMR6", 5.98, (403.63, 466.88, 407.28, 472.86), 468.04),
    ('1', "CMR6", 5.98, (407.28, 466.88, 410.94, 472.86), 468.04),
    ('t', "CMR9", 8.97, (415.02, 462.49, 418.60, 471.46), 464.23),
    ('o', "CMR9", 8.97, (418.60, 462.49, 423.21, 471.46), 464.23),
    ('i', "CMR9", 8.97, (426.79, 462.49, 429.35, 471.46), 464.23),
    ('d', "CMR9", 8.97, (429.35, 462.49, 434.47, 471.46), 464.23),
    ('e', "CMR9", 8.97, (434.47, 462.49, 438.57, 471.46), 464.23),
    ('n', "CMR9", 8.97, (438.57, 462.49, 443.69, 471.46), 464.23),
    ('t', "CMR9", 8.97, (443.44, 462.49, 447.02, 471.46), 464.23),
    ('i', "CMR9", 8.97, (447.02, 462.49, 449.58, 471.46), 464.23),
    ('f', "CMR9", 8.97, (449.58, 462.49, 452.39, 471.46), 464.23),
    ('y', "CMR9", 8.97, (452.39, 462.49, 457.26, 471.46), 464.23),
    ('n', "CMR9", 8.97, (460.84, 462.49, 465.95, 471.46), 464.23),
    ('a', "CMR9", 8.97, (465.95, 462.49, 470.56, 471.46), 464.23),
    ('m', "CMR9", 8.97, (470.56, 462.49, 478.24, 471.46), 464.23),
    ('e', "CMR9", 8.97, (478.24, 462.49, 482.34, 471.46), 464.23),
    ('d', "CMR9", 8.97, (482.34, 462.49, 487.46, 471.46), 464.23),
    ('e', "CMR9", 8.97, (491.04, 462.49, 495.14, 471.46), 464.23),
    ('n', "CMR9", 8.97, (495.14, 462.49, 500.26, 471.46), 464.23),
    ('t', "CMR9", 8.97, (500.01, 462.49, 503.60, 471.46), 464.23),
    ('i', "CMR9", 8.97, (503.60, 462.49, 506.16, 471.46), 464.23),
    ('t', "CMR9", 8.97, (506.16, 462.49, 509.74, 471.46), 464.23),
    ('i', "CMR9", 8.97, (509.74, 462.49, 512.30, 471.46), 464.23),
    ('e', "CMR9", 8.97, (512.30, 462.49, 516.40, 471.46), 464.23),
    ('s', "CMR9", 8.97, (516.40, 462.49, 520.04, 471.46), 464.23),
    ('.', "CMR9", 8.97, (520.04, 462.49, 522.60, 471.46), 464.23),
    ('W', "CMR9", 8.97, (528.21, 462.49, 537.68, 471.46), 464.23),
    ('e', "CMR9", 8.97, (536.93, 462.49, 541.02, 471.46), 464.23),
    ('a', "CMR9", 8.97, (544.59, 462.49, 549.20, 471.46), 464.23),
    ('s', "CMR9", 8.97, (549.20, 462.49, 552.84, 471.46), 464.23),
    ('-', "CMR9", 8.97, (552.84, 462.49, 555.91, 471.46), 464.23),
]


def _line(row, marker=None):
    gs = []
    for k, (t, font, size, rect, base) in enumerate(row):
        if marker is not None and font == "CMR6":
            t = marker
        tex = texmap.TexToken(t, "atom", None, "corpus") if t.isdigit() else texmap.UNKNOWN
        gs.append(dm.GlyphNode(id="g%d" % k, page=1, rect=rect, text=t, cid=0, glyphname=t,
                               fontname="ABCDEF+" + font, family="text-cm", size=size, tex=tex,
                               matrix=(size, 0, 0, size, rect[0], base)))
    return dm.LineNode(id="l", page=1, rect=(316.81, 462.38, 555.91, 472.02), type="text", glyphs=gs)


def _read(line):
    return " ".join(dm.span_reading_text(s) for s in line.spans)


def test_the_word_before_its_marker_is_prose():
    out = _read(_line(_ROW))
    assert "tagger" in out and "{}^{11}" in out, out
    assert "mathrm{tagger}" not in out, out


def test_a_raised_zero_stays_on_its_name():
    out = _read(_line(_ROW, marker="0"))
    assert r"\mathrm{tagger}^{00}" in out, out
