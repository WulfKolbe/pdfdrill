r"""A connective standing a quad from its formula keeps the quad (held-out lib:9b9d0d0e9249 p22).

The page sets `or \quad C = 3R` under `C = 3k_B \quad per atom`; written with one space, the judge put the C
1.66 em to the left. Only beside one short word: beside any text span the gap reached diagram labels, running
heads and table rows (2606 lines of 661 pages), where the gap is the layout's.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")
_N = [0]


def _g(text, x0, w, font, family, latex=None, size=10.0):
    _N[0] += 1
    tex = texmap.TexToken(latex, "atom", None, "corpus") if latex else texmap.UNKNOWN
    return dm.GlyphNode(id="g%d" % _N[0], page=1, rect=(x0, 100.0, x0 + w, 110.0), text=text, cid=0,
                        glyphname=None, fontname=font, family=family, size=size, tex=tex,
                        matrix=(size, 0, 0, size, x0, 108.0))


def _spans(word, gap):
    gs = [_g(ch, 100.0 + 5 * i, 5.0, "ABCDEF+CMR10", "text") for i, ch in enumerate(word)]
    text = dm.Span(id="s1", kind="text", rect=(100.0, 100.0, 100.0 + 5 * len(word), 110.0), glyphs=gs)
    x = 100.0 + 5 * len(word) + gap
    maths = dm.Span(id="s2", kind="math", rect=(x, 100.0, x + 7.0, 110.0),
                    glyphs=[_g("C", x, 7.0, "ABCDEF+CMMI10", "math-italic", "C")])
    return [text, maths]


def test_a_connective_a_quad_from_its_formula_keeps_the_quad():
    out = dm._join_span_texts(_spans("or", 20.0))
    assert out.startswith("or \\hspace{1.67em}$"), out


def test_a_word_space_stays_one_space():
    assert "\\hspace" not in dm._join_span_texts(_spans("or", 3.3))


def test_a_long_text_span_keeps_one_space():
    assert "\\hspace" not in dm._join_span_texts(_spans("whereupon", 20.0))


@pytest.mark.parametrize("word", ["max", "mod", "j", "PR"])
def test_an_operator_name_or_a_label_is_no_connective(word):
    """Any word of up to six letters took the gap of an operator name (`max`, `mod`), a diagram label (`j`) or a
    table's letters (3197517 p7, 2002.06055 p278): their gaps are the layout's."""
    assert "\\hspace" not in dm._join_span_texts(_spans(word, 20.0))


@pytest.mark.parametrize("word", ["so", "forall", "For"])
def test_so_and_for_all_are_connectives(word):
    assert "\\hspace" in dm._join_span_texts(_spans(word, 20.0))
