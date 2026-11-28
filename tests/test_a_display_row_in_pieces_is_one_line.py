r"""lib:58cb38b964dd p265 (held-out draw): three causes on one page.

- `\frac{\eta_R(\hat v_1^i \hat v_2^j)-..}{p^{1+e_0}v_1^{1+e_1}} \equiv
  \frac{..}{..}` reached the bar pass in many rows (scripts, bases, hats),
  so merging the one row nearest above and below each bar left fragments,
  and the second bar, whose row already straddled it, was dropped;
- `\frac{1}{(1-x^p)(1-x_2)}`: a lone upright `1` over maths is a fraction;
- `|\widehat{v}_1|`: the bar beside the hat is not under it.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
structure = pytest.importorskip("pdfreader.structure")
texmap = pytest.importorskip("pdfreader.texmap")


def _n(text, x0, x1, base, math=True, size=10.0):
    return SimpleNamespace(text=text, rect=(x0, base - 2, x1, base + 8),
                           baseline=base, is_math=math, size=size)


BAR = SimpleNamespace(rect=(260.7, 629.0, 377.0, 629.0))


def test_fragments_of_a_display_row_join_the_bar_row():
    # p265's first display row, as the grouper handed it over (baselines)
    row = [_n("v", 262, 267, 633.3), _n("p", 262, 267, 618.7)]
    hats = [_n("1", 268, 272, 630.6), _n("2", 280, 284, 630.6)]
    sups = [_n("1", 270, 274, 621.6), _n("+", 274, 280, 621.6),
            _n("e", 280, 284, 621.6, math=True)]
    groups = [row, hats, sups]
    dm._absorb_band(groups, 0, BAR, 9.96)
    assert groups[1] == [] and groups[2] == []
    assert len(groups[0]) == 7


def test_a_prose_line_near_the_bar_is_not_absorbed():
    row = [_n("v", 262, 267, 633.3), _n("p", 262, 267, 618.7)]
    prose = [_n(c, 262 + 5 * i, 267 + 5 * i, 638.0, math=False)
             for i, c in enumerate("thee")]  # 0.9 em above the bar
    groups = [row, prose]
    dm._absorb_band(groups, 0, BAR, 9.96)
    assert groups[1] == prose


def test_a_row_reaching_beyond_the_band_is_not_absorbed():
    row = [_n("v", 262, 267, 633.3)]
    far = [_n("1", 270, 274, 621.6), _n("x", 280, 284, 605.0)]
    groups = [row, far]
    dm._absorb_band(groups, 0, BAR, 9.96)
    assert groups[1] == far


def test_a_row_outside_the_bar_is_not_absorbed():
    row = [_n("v", 262, 267, 633.3)]
    beside = [_n("1", 100, 104, 621.6)]
    groups = [row, beside]
    dm._absorb_band(groups, 0, BAR, 9.96)
    assert groups[1] == beside


def test_a_full_size_row_a_line_away_is_not_absorbed():
    # lib:1a36bfe66b9c p154 page 3: `G_1(\tau) = -G_1(\tau).`, no word,
    # 1.43 em under a bar of the line above
    row = [_n("v", 262, 267, 633.3)]
    line = [_n("G", 262, 270, 614.7), _n("1", 270, 274, 612.0, size=7.0)]
    groups = [row, line]
    dm._absorb_band(groups, 0, BAR, 9.96)
    assert groups[1] == line


# --- a number over maths ----------------------------------------------------
_K = [0]


def _g(text, x0, base, font, family, latex=None, w=5.0, size=10.0):
    _K[0] += 1
    tex = (texmap.TexToken(latex, "atom", None, "corpus") if latex
           else texmap.UNKNOWN)
    return dm.GlyphNode(
        id="k%d" % _K[0], page=1, rect=(x0, base - 2, x0 + w, base + size - 2),
        text=text, cid=0, glyphname=None, fontname=font, family=family,
        size=size, tex=tex, matrix=(size, 0, 0, size, x0, base))


def test_a_lone_digit_over_maths_is_a_fraction():
    bar = dm.RuleNode(id="r", page=1, rect=(361.2, 332.4, 431.4, 332.4))
    one = [_g("1", 393.0, 337.0, "X+CMR10", "text")]
    den = [_g("1", 362.0 + 7 * i, 323.0, "X+CMR10", "text") if c == "1" else
           _g(c, 362.0 + 7 * i, 323.0, "X+CMMI10", "math-italic", c)
           for i, c in enumerate("1x1x")]
    assert dm._rule_role(bar, one + den, 10.0, [bar],
                         page_width=430.0) == "fraction"


# --- the bar beside the hat -------------------------------------------------
def test_a_bar_beside_the_hat_is_not_under_it():
    # p265's `|\widehat{v}_1|`: the bar ends 0.1 pt before the hat begins,
    # its centre 0.01 pt inside the old 0.15 em margin
    def box(name, x0, x1, family, text):
        size, base = 9.96, 665.99
        return dm.GlyphNode(
            id="h%s" % name, page=1, rect=(x0, base, x1, base + size),
            text=text, cid=1, glyphname=name, fontname="T+CMMI10",
            family=family, size=size, tex=texmap.project(family, name),
            matrix=(size, 0, 0, size, x0, base))
    bar = box("bar", 467.44, 470.21, "math-symbol", "|")
    hat = box("hatwide", 470.31, 475.84, "math-extension", "^")
    v = box("v", 470.20, 475.03, "math-italic", "v")
    out = structure.to_tex([bar, hat, v])
    assert out is not None
    assert "\\widehat{v}" in out.replace(" ", "")
    assert "\\widehat{|" not in out.replace(" ", "")
