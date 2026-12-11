r"""A display is one formula: the glyphs TeX stacks, and the text-face pieces of its maths.

eqlists T1 (300 author displays of 10 arXiv documents, judged by ink): TeX's `\cong` is two glyphs, a
`\sim` raised over an `=`, one box wide (arxiv.1205.3463v2 p54: `similar` CMSY10 and `equal` CMR10 share
x=[326.4, 334.9], the `\sim` 3.5 pt higher). Read apart, the `\sim` became a line of its own and the
display said `=`.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


def _g(ch, name, font, x0, x1, base, latex, family):
    return dm.GlyphNode(id="%s%s" % (name, base), page=1, rect=(x0, base - 0.5, x1, base + 10.4), text=ch, cid=0,
                        glyphname=name, fontname=font, family=family, size=10.9091,
                        tex=dm.TexToken(latex, "atom", None, "corpus"), matrix=(10.9091, 0, 0, 10.9091, x0, base))


def test_a_sim_raised_over_an_equals_sign_is_cong():
    eq = _g("=", "equal", "QHEESH+CMR10", 326.4, 334.9, 683.86, "=", "text-cm")
    sim = _g("∼", "similar", "WDAWZD+CMSY10", 326.4, 334.9, 687.34, r"\sim", "math-symbol")
    out = dm._merge_stacked_relations([eq, sim])
    assert len(out) == 1 and out[0].tex.latex == r"\cong" and out[0].text == "≅"


def test_a_sim_beside_an_equals_sign_stays_two_relations():
    eq = _g("=", "equal", "QHEESH+CMR10", 326.4, 334.9, 683.86, "=", "text-cm")
    sim = _g("∼", "similar", "WDAWZD+CMSY10", 340.0, 348.5, 683.86, r"\sim", "math-symbol")
    out = dm._merge_stacked_relations([eq, sim])
    assert [g.tex.latex for g in out] == ["=", r"\sim"]


def test_a_display_line_takes_back_its_text_face_pieces():
    r"""arxiv.2002.06055 sets its maths in mathpazo: its italic letters are the text italic and its commas the
    text roman, so a display came out as several `$...$` spans with text between, and stayed inline."""
    assert dm._as_display(r"$\Delta_{A} = \{(a, a) : a \in A\} \subseteq A \times$ \textit{A}.", "math") == \
        "\\[\n\\Delta_{A} = \\{(a, a) : a \\in A\\} \\subseteq A \\times A.\n\\]"
    assert dm._as_display(r"$\mathsf{B}(X$, $Y)$", "math") == "\\[\n\\mathsf{B}(X, Y)\n\\]"
    assert dm._as_display(r"$p_{1}\theta = \phi p_{1}$ and $p_{2}\theta = \varphi p_{2}$.", "math", "equation") == \
        "\\[\np_{1}\\theta = \\phi p_{1}\\text{ and }p_{2}\\theta = \\varphi p_{2}.\n\\]"
    # ...words only where the classifier found the line centred: typed `math` by its maths
    # glyphs alone, `$x$ and $y$.` may end a paragraph
    assert dm._as_display(r"$x$ and $y$.", "math", "math") == r"$x$ and $y$."


def test_a_sentence_with_maths_stays_inline():
    for t in (r"Let $x$", r"$x$ and $y$ then", r"We have $x$ and the theorem follows from $y$",
              r"$H^{i}(X$ proét $, \mathbb{L})$"):
        assert dm._as_display(t, "math") == t
