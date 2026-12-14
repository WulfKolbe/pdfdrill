r"""2002.06055 draws every arrow (a stroke and a filled tip): p42's
`\mathsf{B}(X, Y) \to \mathsf{B}(X, Z)` read without it."""
import sys
from pathlib import Path

import pytest
from pdfdrill_pdfminer.layout import LTCurve, LTLine

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import docmodel_six as dm
from pdfreader.texmap import TexToken

BASE, AXIS = 100.0, 102.5


def _g(text, x, w=6.0, base=BASE, size=10.0):
    return dm.GlyphNode(
        id=f"g{x}-{base}", page=1, rect=(x, base - 0.2 * size, x + w, base + 0.8 * size),
        text=text, cid=0, glyphname=text, fontname="CMMI10", family="math-italic",
        size=size, tex=TexToken(text, "atom", None, "t"), matrix=(1, 0, 0, 1, x, base))


def _shaft(x0, x1, y=AXIS):
    return LTLine(0.448, (x0, y), (x1, y))


def _tip(x, y=AXIS, way=1):
    """the 4-point dart of p42, its point at x"""
    return LTCurve(0.448, [(x, y), (x - 3.3 * way, y + 1.6), (x - 2.1 * way, y), (x - 3.3 * way, y - 1.7)],
                   stroke=False, fill=True)


def _read(items, glyphs, rules=()):
    return dm._read_drawn_arrows(items, list(glyphs), list(rules), 10.0, 1)


def _tex(glyphs):
    return [g.tex.latex for g in sorted(glyphs, key=lambda g: g.rect[0])]


ROW = [_g("F", 0.0), _g("G", 30.0)]


@pytest.mark.parametrize("items,tex", [
    ([_shaft(10, 23.4), _tip(25.5)], r"\to"),
    ([_shaft(12.6, 26), _tip(10.5, way=-1)], r"\leftarrow"),
    ([_shaft(12.6, 23.4), _tip(25.5), _tip(10.5, way=-1)], r"\leftrightarrow"),
])
def test_a_stroke_with_a_tip_between_two_letters(items, tex):
    glyphs, _ = _read(items, ROW)
    assert _tex(glyphs) == ["F", tex, "G"]


def test_its_label_is_its_label_and_its_stroke_no_fraction_bar():
    label = [_g("f", 14.0, 3.0, AXIS + 4.5, 7.0), _g("1", 17.2, 3.0, AXIS + 8.6, 5.0)]
    stroke = dm.RuleNode(id="r", page=1, rect=(10, AXIS, 23.4, AXIS))
    glyphs, rules = _read([_shaft(10, 23.4), _tip(25.5)], ROW + label, [stroke])
    assert _tex(glyphs) == ["F", r"\xrightarrow{f^{1}}", "G"]
    assert rules == []
    arrow = next(g for g in glyphs if g.text == "\u2192")
    assert arrow.rect[3] >= max(g.rect[3] for g in label)      # the line's box holds the label


@pytest.mark.parametrize("items,glyphs", [
    ([_shaft(10, 23.4)], ROW),                                                  # a rule
    ([_shaft(10, 23.4), _tip(25.5)], ROW[:1]),                                  # nothing follows
    ([_shaft(10, 23.4, 96.0), _tip(25.5, 96.0)], ROW),                          # under the row
    ([_shaft(10, 23.4), _tip(25.5), _tip(22.5)], ROW),                          # two heads: \twoheadrightarrow
    ([_shaft(10, 23.4), _tip(25.5), LTLine(0.448, (3, 96), (3, 70))], ROW),     # a square's corner
])
def test_what_is_not_an_arrow_of_the_row_is_left(items, glyphs):
    out, _ = _read(items, glyphs)
    assert _tex(out) == _tex(glyphs)


def test_the_line_above_is_no_label():
    """2002.06055 p308: an integral of the line above stood over `F \\to E`"""
    above = [_g("n", 4.0, base=AXIS + 8.6), _g("I", 14.0, base=AXIS + 6.6), _g("i", 25.0, base=AXIS + 8.6)]
    glyphs, _ = _read([_shaft(10, 23.4), _tip(25.5)], ROW + above)
    assert [g.tex.latex for g in glyphs if g.baseline == BASE and g.text == "\u2192"] == [r"\to"]
    assert len(glyphs) == 6


def test_a_letter_over_the_arrow_alone_is_its_label():
    """p323's `\\xrightarrow{\\theta_{f,Y}^{-1}}` is set at full size"""
    glyphs, _ = _read([_shaft(10, 23.4), _tip(25.5)], ROW + [_g("t", 14.0, base=AXIS + 6.0)])
    assert _tex(glyphs) == ["F", r"\xrightarrow{t}", "G"]
