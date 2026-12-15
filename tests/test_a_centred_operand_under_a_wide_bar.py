r"""A wide bar with maths above and one italic operand centred below is a fraction (lib:a5bfafbb1e44 p8).

`\frac{2r_1[\cos^2(\theta+90^\circ)-1]}{r_2}` is 9.6 em wide at 8 pt, and its denominator is a text-italic `r_2`.
Past 8 em a side counted only when it held a maths-font glyph, since 0864 p4's table rules (11.7 em) have rows of
single letters on both sides. A denominator centred under the bar at half its width is no table row.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

D = pytest.importorskip("pdfreader.docmodel_six")
from pdfreader.texmap import UNKNOWN


def g(x0, text, baseline, size=8.0, family="text", font="ABC+CharisSIL-Italic"):
    return D.GlyphNode(id="g%s_%s" % (x0, baseline), page=1, rect=(x0, baseline - 0.2 * size, x0 + 0.5 * size,
                                                                   baseline + 0.7 * size),
                       text=text, cid=0, glyphname=None, fontname=font, family=family, size=size, tex=UNKNOWN,
                       matrix=(size, 0, 0, size, x0, baseline))


def _numerator():
    return ([g(334.2 + 4.5 * k, c, 449.6) for k, c in enumerate("2r[cos")]
            + [g(362.0, "θ", 449.6, family="math-italic", font="ABC+STIX-Italic")]
            + [g(366.0 + 4.5 * k, c, 449.6) for k, c in enumerate("+90)-1]")])


def test_an_italic_operand_centred_under_a_wide_bar_is_a_denominator():
    rule = D.RuleNode(id="r", page=1, rect=(334.2, 446.0, 410.6, 446.3))
    glyphs = _numerator() + [g(369.2, "r", 438.7), g(373.2, "2", 437.5, size=5.2)]
    assert D._rule_role(rule, glyphs, 8.0, [rule], page_width=600.0) == "fraction"


def test_a_row_of_letters_the_bar_s_width_is_no_denominator():
    rule = D.RuleNode(id="r", page=1, rect=(334.2, 446.0, 410.6, 446.3))
    glyphs = _numerator() + [g(335.0 + 12.0 * k, c, 438.7) for k, c in enumerate("aaaaab")]
    assert D._rule_role(rule, glyphs, 8.0, [rule], page_width=600.0) == "separator"
