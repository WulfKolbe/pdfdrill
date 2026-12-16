r"""Word sets `dR_x/d\varsigma` with the `x` of `R_x` 1.5 pt over the fraction bar. The bar was read as
`\underline{x}`, and numerator and denominator came out two lines apart. A script hung on a full-size glyph standing
on the bar is part of that glyph's row; a letter of the text line above is no such base (`\tfrac{1}{2}` inline)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

texmap = pytest.importorskip("pdfreader.texmap")
dm = pytest.importorskip("pdfreader.docmodel_six")


def _g(k, t, size, rect, base, font="Times-Italic"):
    return dm.GlyphNode(id="g%d" % k, page=1, rect=rect, text=t, cid=0, glyphname=t,
                        fontname="ABCDEF+" + font, family="text", size=size, tex=texmap.UNKNOWN,
                        matrix=(size, 0, 0, size, rect[0], base))


# lib:2ffb2566c9f4 p78: `dR_x / d\varsigma = (` -- the bar and every glyph near it, the paren's pieces too: one
# `\u239c` stands 0.5 pt over the bar
_DRX = [("d", 11.0, (180.06, 480.39, 185.56, 491.39), 482.64), ("d", 11.0, (182.55, 464.76, 188.05, 475.76), 467.01),
        ("R", 11.0, (185.56, 480.39, 192.28, 491.39), 482.64), ("ς", 11.0, (188.09, 467.02, 195.34, 478.02), 467.02),
        ("x", 6.38, (192.18, 478.59, 195.01, 484.96), 479.89), ("=", 11.0, (199.74, 475.42, 205.78, 486.42), 475.42, "Symbol"),
        ("\u239b", 11.0, (208.25, 491.43, 212.47, 502.43), 491.43, "Symbol"),
        ("\u239d", 11.0, (208.25, 458.49, 212.47, 469.49), 458.49, "Symbol"),
        ("\u239c", 11.0, (208.25, 478.93, 212.47, 489.93), 478.93, "Symbol"),
        ("\u239c", 11.0, (208.25, 468.46, 212.47, 479.46), 468.46, "Symbol")]

# arxiv 1709.07941 p3: `d(q, p) = \tfrac{1}{2}\sum_k`, the text line above running across its bar
_HALF = [("=", 9.96, (224.80, 311.15, 232.55, 321.12), 313.09), ("w", 9.96, (232.00, 322.89, 239.19, 332.85), 325.04),
         ("1", 6.97, (236.59, 315.66, 240.56, 322.63), 317.01), ("2", 6.97, (236.59, 308.30, 240.56, 315.27), 309.65),
         ("e", 9.96, (239.19, 322.89, 243.61, 332.85), 325.04), ("∑", 9.96, (243.42, 314.58, 253.94, 324.54), 320.56)]


def test_the_word_fraction_bar_is_a_fraction():
    gs = [_g(k, *x) for k, x in enumerate(_DRX)]
    bar = dm.RuleNode(id="r", page=1, rect=(179.40, 478.39, 196.96, 478.39))
    assert dm._rule_role(bar, gs, 11.0) == "fraction"


def test_an_inline_half_keeps_its_bar():
    gs = [_g(k, *x) for k, x in enumerate(_HALF)]
    bar = dm.RuleNode(id="r", page=1, rect=(236.59, 315.58, 240.56, 315.58))
    assert dm._rule_role(bar, gs, 9.96) == "fraction"


def test_numerator_and_denominator_spell_no_word():
    # in x-order the `d` of `dR_x` over the bar and the `d` of `d\varsigma` under it touch: no word `dd`
    gs = [_g(k, *x) for k, x in enumerate(_DRX)]
    assert not dm._has_prose_word(gs)
