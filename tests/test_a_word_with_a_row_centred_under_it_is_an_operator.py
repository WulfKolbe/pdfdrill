r"""A word with a row centred under it is an operator with limits (lib:2fc194213cbc p3):
`\underset{\Sigma:\partial\Sigma=\Gamma}{\text{minimize}} \text{Area}(\Sigma)` read `\text{minimize}\Sigma : ..`,
the limit inline after the word.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
structure = pytest.importorskip("pdfreader.structure")
texmap = pytest.importorskip("pdfreader.texmap")
_N = [0]


def _g(ch, x0, w, size, base, font="ABC+LinLibertineT", family="text"):
    _N[0] += 1
    return dm.GlyphNode(id="g%d" % _N[0], page=1, rect=(x0, base - 0.2 * size, x0 + w, base + 0.7 * size),
                        text=ch, cid=0, glyphname=ch, fontname=font, family=family, size=size,
                        tex=texmap.TexToken(ch, "atom", None, "corpus"), matrix=(size, 0, 0, size, x0, base),
                        stream=_N[0])


def _word(x0=405.5):
    return [_g(c, x0 + 4.25 * k, 4.2, 9.0, 366.6) for k, c in enumerate("minimize")]


def test_the_word_becomes_one_operator_and_takes_its_limit():
    gs = _word() + [_g("k", 420.0, 3.5, 6.3, 360.0, font="ABC+rtxmi7", family="math-italic")]
    out = structure._word_operators(gs)
    ops = [g for g in out if (g.tex.latex or "").startswith(r"\operatorname*{")]
    assert len(out) == 2 and ops and ops[0].tex.latex == r"\operatorname*{minimize}"
    assert r"\operatorname*{minimize}\limits_{k}" in structure.to_tex(out)


def test_a_word_with_nothing_under_it_stays_letters():
    gs = _word()
    assert structure._word_operators(gs) == gs


def test_a_row_off_the_word_s_middle_is_no_limit():
    gs = _word() + [_g("k", 442.0, 3.5, 6.3, 360.0, font="ABC+rtxmi7", family="math-italic")]
    assert len(structure._word_operators(gs)) == len(gs)
