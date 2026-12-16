r"""A word centred under a wide bar, facing maths, is a denominator: a function's name such as `count(M_t)`
(ldow2014 p6's inner fraction is 13.4 em wide). Past 8 em only a single italic letter counted, so the bar was read
as a separator and its two rows as two lines."""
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


def test_a_word_centred_under_a_wide_bar_is_a_denominator():
    rule = D.RuleNode(id="r", page=1, rect=(334.2, 446.0, 410.6, 446.3))
    glyphs = _numerator() + [g(355.0 + 4.0 * k, c, 438.7) for k, c in enumerate("count(M)")]
    assert D._rule_role(rule, glyphs, 8.0, [rule], page_width=600.0) == "fraction"


def test_a_row_of_upright_words_the_bar_s_width_is_no_denominator():
    rule = D.RuleNode(id="r", page=1, rect=(334.2, 446.0, 410.6, 446.3))
    glyphs = _numerator() + [g(335.0 + 4.0 * k, c, 438.7, font="ABC+CharisSIL") for k, c in enumerate("count")]
    assert D._rule_role(rule, glyphs, 8.0, [rule], page_width=600.0) == "separator"
