"""Held-out lib:a9db7ec66ffd p2 sets four \\underbrace's with MathTime's tips
(`bracehtipupleft` .. `bracehtipupright`). merge_fragments read each tip as
"brace" + "left"/"right" and wrote tall `\\left\\{ \\right\\}` pairs the page
does not draw. Four tips on one baseline are one brace of their width."""
import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


def _tip(name, x0, x1, base=100.0):
    return dm.GlyphNode(id="g%s" % x0, page=1, rect=(x0, base - 3, x1, base + 3),
                        text="", cid=0, glyphname=name, fontname="X+MTEX",
                        family="math-extension", size=10.0,
                        tex=dm.TexToken(None, "fragment", None, "corpus"),
                        matrix=(10, 0, 0, 10, x0, base))


def test_four_tips_are_one_underbrace_of_their_width():
    tips = [_tip(n, x, x + 4) for n, x in zip(dm._HBRACE_UNDER, (10, 25, 29, 46))]
    out, gone = dm._horizontal_braces(tips)
    assert gone == 3 and len(out) == 1
    assert out[0].tex.latex == r"\underbrace{\hspace{40.0pt}}"


def test_an_overbrace_is_an_overbrace():
    tips = [_tip(n, x, x + 4) for n, x in zip(dm._HBRACE_OVER, (10, 25, 29, 46))]
    out, _ = dm._horizontal_braces(tips)
    assert out[0].tex.latex.startswith(r"\overbrace")


def test_a_lone_tip_is_never_a_fence():
    out, _ = dm.merge_fragments([_tip("bracehtipupleft", 10, 14)])
    assert all(g.tex.latex is None or r"\left" not in g.tex.latex for g in out)
