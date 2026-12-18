r"""A binary at the head of a maths span takes the number before it, and a brace's label keeps its face.

`(3+3+4+4=14 Punkte)` set in the text face read `(3 $+ 3 + 4 + 4 = 14$`: the `+` is maths and the figure before it
is not. And the labels under four underbraces, set in Times italic, read `\text{scalar}`, upright."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")

_TIMES = "ABCDEF+NimbusRomNo9L-Regu"


def _g(text, x0, x1, font=_TIMES, size=10.9, base=600.0):
    return dm.GlyphNode(id=f"g{x0}", page=1, rect=(x0, base - 0.2 * size, x1, base + 0.7 * size), text=text, cid=-1,
                        glyphname=None, fontname=font, family="text", size=size,
                        tex=texmap.TexToken(text, "atom", None, "corpus"), matrix=(size, 0, 0, size, x0, base))


def _span(kind, gs):
    return dm.Span(id=kind, kind=kind, rect=dm._rect_of(gs), glyphs=gs, rules=[], line_size=10.9)


def test_the_figure_before_a_plus_is_its_operand():
    text = _span("text", [_g("(", 233.78, 237.42), _g("3", 237.42, 242.87)])
    maths = _span("math", [_g("+", 246.56, 252.71), _g("3", 256.39, 261.84)])
    out = dm._left_operand_into_maths([text, maths])
    assert ["".join(g.text for g in sp.glyphs) for sp in out] == ["(", "3+3"]


def test_a_figure_inside_a_word_stays_in_the_word():
    text = _span("text", [_g("x", 230.0, 236.0), _g("3", 236.0, 241.0)])
    maths = _span("math", [_g("+", 245.0, 251.0), _g("3", 255.0, 260.0)])
    out = dm._left_operand_into_maths([text, maths])
    assert ["".join(g.text for g in sp.glyphs) for sp in out] == ["x3", "+3"]


def test_a_label_keeps_its_italic():
    it = "ABCDEF+TimesLTStd-Italic"
    label = [_g(c, 100.0 + 4.0 * k, 104.0 + 4.0 * k, font=it) for k, c in enumerate("scalar")]
    assert dm._label_latex(label) == r"\text{\textit{scalar}}"
