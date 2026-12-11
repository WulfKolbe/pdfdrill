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
texmap = pytest.importorskip("pdfreader.texmap")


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


def test_an_accented_letter_of_an_upright_word_stays_upright():
    r"""arxiv.1205.3463v2: `X_{\mathrm{pro\acute{e}t}}` came out with its `é` in maths italic."""
    assert dm._as_display(r"$X_{\mathrm{pro}\acute{e}\mathrm{t}}$", "math") == "\\[\nX_{\\mathrm{pro\\acute{e}t}}\n\\]"
    assert dm._as_display(r"$\acute{e} + x$", "math") == "\\[\n\\acute{e} + x\n\\]"


_WN = [0]


def _wg(t, x, w, font, fam, latex=None, size=10.91, base=654.58):
    _WN[0] += 1
    tex = texmap.TexToken(latex, "atom", None, "corpus") if latex else texmap.UNKNOWN
    return dm.GlyphNode(id="w%d" % _WN[0], page=1, rect=(x, base - 0.25 * size, x + w, base + 0.75 * size),
                        text=t, cid=0, glyphname=None, fontname=font, family=fam, size=size, tex=tex,
                        matrix=(size, 0, 0, size, x, base))


def _proet_line(shift=0.0):
    """arxiv.1205.3463v2 p34's `H^i(X_{pro\\acute{e}t}, \\mathbb{L}) = 0`, its glyphs as read."""
    mi, r8, r = "A+CMMI10", "A+CMR8", "A+CMR10"
    gl = [_wg("H", 134, 9.1, mi, "math-italic", "H"), _wg("i", 143.5, 2.9, "A+CMMI8", "math-italic", "i", 7.97, 659.0),
          _wg("(", 152.5, 4.3, r, "text-cm", "("), _wg("X", 156.7, 9.1, mi, "math-italic", "X")]
    for ch, x0, x1 in (("p", 165.7, 170.4), ("r", 170.4, 173.7), ("o", 173.8, 178.0), ("é", 177.7, 182.0), ("t", 181.8, 185.1)):
        gl.append(_wg(ch, x0 + shift, x1 - x0, r8, "text-cm", "\\acute{e}" if ch == "é" else None, 7.97, 652.78))
    gl += [_wg(",", 185.5 + shift, 3, mi, "math-italic", ","), _wg("L", 190.3 + shift, 7.3, "A+MSBM10", "ams-symbol", "\\mathbb{L}"),
           _wg(")", 199 + shift, 4.3, r, "text-cm", ")"), _wg("=", 206 + shift, 8.5, r, "text-cm", "="),
           _wg("0", 217.5 + shift, 5.5, r, "text-cm", "0")]
    xs = [q.rect for q in gl]
    return dm.LineNode(id="l1", page=1, type="text", glyphs=gl,
                       rect=(min(q[0] for q in xs), min(q[1] for q in xs), max(q[2] for q in xs), max(q[3] for q in xs)))


def test_a_word_set_as_a_script_is_a_script():
    r"""p34: `proét` in CMR8, 1.8 pt below the line, flush against `X`, is X's subscript.

    It came out as a text span between two maths spans, `$H^i(X$ proét $, \mathbb{L}) = 0$`.
    """
    spans = dm._spans(_proet_line())
    assert [sp.kind for sp in spans] == ["math"]
    assert r"X_{\mathrm{pro}\acute{e}\mathrm{t}}" in dm.span_reading_text(spans[0])


def test_a_small_word_apart_from_its_neighbour_is_not_a_script():
    """The same word a word-space (3 pt) right of the `X` is not X's subscript."""
    spans = dm._spans(_proet_line(shift=3.0))
    assert "math" in [sp.kind for sp in spans] and "text" in [sp.kind for sp in spans]
