r"""A 3x3 matrix that Word builds from Symbol's paren pieces reads as one matrix: `R_x(\varsigma) =
\begin{pmatrix} .. \end{pmatrix}` (fences built taller than \Bigg are the content's, as `pmatrix` builds them). Word sets its middle row on the line's baseline, beside the left-hand side,
and its entries hold `cos` and `sin`; each of these had kept the rows apart."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

texmap = pytest.importorskip("pdfreader.texmap")
dm = pytest.importorskip("pdfreader.docmodel_six")

# text, font, glyph name, size, rect, baseline, latex, kind -- one row of the page (lib:2ffb2566c9f4 p78, eq. 3.10)
_ROW = [
    ("R", "Times-Italic", "R", 11, (232.2, 191.4, 239.0, 202.4), 193.6, None, "unknown"),
    ("x", "Times-Italic", "x", 6.38, (238.8, 189.6, 241.7, 196.0), 190.9, None, "unknown"),
    ("(", "Times-Roman", "parenleft", 11, (243.2, 191.2, 246.9, 202.2), 193.6, "(", "atom"),
    ("ς", "Symbol", "sigma1", 11, (246.3, 193.6, 253.6, 204.6), 193.6, r"\varsigma", "atom"),
    (")", "Times-Roman", "parenright", 11, (252.3, 191.2, 255.9, 202.2), 193.6, ")", "atom"),
    ("=", "Symbol", "equal", 11, (258.2, 193.6, 264.3, 204.6), 193.6, "=", "atom"),
    ("⎝", "Symbol", "parenleftbt", 11, (266.8, 176.7, 271.0, 220.6), 176.7, r"\Biggl(", "delimiter"),
    ("1", "Times-Roman", "one", 11, (272.4, 207.7, 277.9, 218.7), 210.1, "1", "atom"),
    ("0", "Times-Roman", "zero", 11, (272.4, 191.2, 277.9, 202.2), 193.6, "0", "atom"),
    ("0", "Times-Roman", "zero", 11, (272.4, 174.7, 277.9, 185.7), 177.1, "0", "atom"),
    ("−", "Symbol", "minus", 11, (288.5, 177.1, 294.5, 188.1), 177.1, "-", "atom"),
    ("c", "Times-Roman", "c", 11, (291.3, 191.2, 296.2, 202.2), 193.6, None, "unknown"),
    ("s", "Times-Roman", "s", 11, (296.0, 174.7, 300.2, 185.7), 177.1, None, "unknown"),
    ("o", "Times-Roman", "o", 11, (296.1, 191.2, 301.6, 202.2), 193.6, None, "unknown"),
    ("0", "Times-Roman", "zero", 11, (299.1, 207.7, 304.6, 218.7), 210.1, "0", "atom"),
    ("i", "Times-Roman", "i", 11, (300.1, 174.7, 303.1, 185.7), 177.1, None, "unknown"),
    ("s", "Times-Roman", "s", 11, (301.6, 191.2, 305.9, 202.2), 193.6, None, "unknown"),
    ("n", "Times-Roman", "n", 11, (303.1, 174.7, 308.6, 185.7), 177.1, None, "unknown"),
    ("ς", "Symbol", "sigma1", 11, (306.6, 193.6, 313.8, 204.6), 193.6, r"\varsigma", "atom"),
    ("ς", "Symbol", "sigma1", 11, (309.4, 177.1, 316.7, 188.1), 177.1, r"\varsigma", "atom"),
    ("c", "Times-Roman", "c", 11, (325.7, 174.7, 330.6, 185.7), 177.1, None, "unknown"),
    ("s", "Times-Roman", "s", 11, (326.5, 191.2, 330.8, 202.2), 193.6, None, "unknown"),
    ("o", "Times-Roman", "o", 11, (330.5, 174.7, 336.0, 185.7), 177.1, None, "unknown"),
    ("i", "Times-Roman", "i", 11, (330.6, 191.2, 333.7, 202.2), 193.6, None, "unknown"),
    ("0", "Times-Roman", "zero", 11, (333.5, 207.7, 339.0, 218.7), 210.1, "0", "atom"),
    ("n", "Times-Roman", "n", 11, (333.6, 191.2, 339.1, 202.2), 193.6, None, "unknown"),
    ("s", "Times-Roman", "s", 11, (336.0, 174.7, 340.3, 185.7), 177.1, None, "unknown"),
    ("ς", "Symbol", "sigma1", 11, (339.9, 193.6, 347.2, 204.6), 193.6, r"\varsigma", "atom"),
    ("ς", "Symbol", "sigma1", 11, (341.0, 177.1, 348.2, 188.1), 177.1, r"\varsigma", "atom"),
    ("⎞", "Symbol", "parenrightbt", 11, (346.9, 176.7, 351.1, 220.4), 176.7, r"\Biggr)", "delimiter"),
]


def _glyphs():
    out = []
    for k, (t, font, name, size, rect, base, lat, kind) in enumerate(_ROW):
        tex = texmap.TexToken(lat, kind, None, "corpus") if lat else texmap.UNKNOWN
        out.append(dm.GlyphNode(id="g%d" % k, page=1, rect=rect, text=t, cid=0, glyphname=name,
                                fontname="ABCDEF+" + font, family="text", size=float(size), tex=tex,
                                matrix=(float(size), 0, 0, float(size), rect[0], base)))
    return out


def test_the_stacked_symbol_paren_is_a_tall_pair():
    assert dm._delimited_spans(_glyphs(), 11.0)


def test_a_subscripted_letter_opens_no_word():
    assert not dm._has_prose_word(_glyphs())


def test_the_matrix_is_built():
    gs = _glyphs()
    line = dm.LineNode(id="l", page=1, rect=(232.2, 174.7, 351.1, 220.6), type="text", glyphs=gs)
    tex = " ".join(dm.span_latex(s) or "" for s in line.spans if s.kind == "math")
    assert r"\begin{pmatrix}1 & 0 & 0 \\ 0 & " in tex, tex
    assert tex.startswith(r"R_{x}"), tex


def test_its_cos_and_sin_are_operators():
    r"""`cos` and `sin` in Times-Roman are `\cos` and `\sin`: `\text{cos}\varsigma` set no thin space."""
    gs = _glyphs()
    line = dm.LineNode(id="l", page=1, rect=(232.2, 174.7, 351.1, 220.6), type="text", glyphs=gs)
    tex = " ".join(dm.span_latex(s) or "" for s in line.spans if s.kind == "math")
    assert r"\cos\varsigma & \sin\varsigma" in tex, tex
    assert r"\text{cos}" not in tex, tex
