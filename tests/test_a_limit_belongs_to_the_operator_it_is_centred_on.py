r"""
TeX ships an operator with its limits as one box, each limit row centred on the operator. So a limit wider than its
operator is still the operator's, 1705.09391 p5's `\sum_{k=\max(0,a_i+b_j-n)}^{\min(a_i,b_j)}`, and two rows under one
operator are two rows, not one above and one below (1909.00741 p4, `\substack`).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

D = pytest.importorskip("pdfreader.docmodel_six")
from pdfreader import structure as S
from pdfreader.texmap import TexToken

N = [0]


def _g(ch, x, y=100.0, size=10.0, w=None, stream=None, kind="atom", tex=None, name=None, ink=None):
    N[0] += 1
    w = w if w is not None else 0.5 * size
    return D.GlyphNode(id=f"g{N[0]}", page=1, rect=(x, y, x + w, y + 0.7 * size), text=ch, cid=0, glyphname=name or ch,
                       fontname="X+CMMI10", family="math-italic", size=size, tex=TexToken(tex or ch, kind, None, "corpus"),
                       matrix=(size, 0, 0, size, x, y), stream=stream if stream is not None else N[0], ink=ink)


def _sum(x, stream=None):
    """a displayed sum: 14 wide, its ink from 94 to 108"""
    return _g("X", x, 107.0, 10.0, 14.0, stream, "bigop", r"\sum", "summationdisplay", (x, 94.0, x + 14.0, 108.0))


def _row(text, middle, y, size=7.0):
    x = middle - 0.25 * size * len(text)
    return [_g(c, x + 0.5 * size * i, y, size) for i, c in enumerate(text)]


def _limits(gs):
    return [("".join(g.text for g in up), "".join(g.text for g in dn)) for b, up, dn in S._scripts_by_base(sorted(gs, key=lambda g: g.rect[0]))
            if b is not None and b.tex.kind == "bigop"]


def test_a_limit_wider_than_its_operator_is_not_dealt_to_the_neighbours():
    """two sums; the second one's limit begins under the first"""
    gs = [_g("a", 80.0)] + _row("n", 107.0, 111.0) + [_sum(100.0)] + _row("jk", 107.0, 85.0)
    gs += _row("mnopqrs", 127.0, 111.0) + [_sum(120.0)] + _row("bcdefgh", 127.0, 85.0) + [_g("x", 137.0)]
    assert _limits(gs) == [("n", "jk"), ("mnopqrs", "bcdefgh")]


def test_two_rows_under_an_operator():
    gs = [_sum(100.0)] + _row("jv", 107.0, 85.0) + _row("kw", 107.0, 76.0) + [_g("x", 117.0)]
    assert S.to_tex(gs).replace(" ", "").startswith(r"\sum\limits_{\substack{jv\\kw}}")


def test_two_rows_a_size_smaller_are_atop():
    gs = [_sum(100.0)] + _row("jv", 107.0, 85.0, 5.0) + _row("kw", 107.0, 78.0, 5.0) + [_g("x", 117.0)]
    assert S.to_tex(gs).replace(" ", "").startswith(r"\sum\limits_{jv\atopkw}")


def test_a_script_of_the_letter_before_stays_with_it():
    """`e^{x}\\sum_{j}`: emitted before the sum and above it, but not centred on it"""
    gs = [_g("e", 92.0), _g("x", 97.0, 104.0, 7.0)] + [_sum(101.0)] + _row("j", 108.0, 85.0) + [_g("y", 117.0)]
    assert _limits(gs) == [("", "j")]


def test_scripts_beside_an_operator_are_not_limits():
    op = _sum(100.0)
    gs = [op, _g("n", 114.5, 108.0, 7.0), _g("m", 114.5, 92.0, 7.0), _g("x", 120.0)]
    assert S._centred_limits(gs, [0], 10.0) == {}
    assert _limits(gs) == [("n", "m")]


def test_a_prime_beside_the_operator_is_kept():
    """lib:1a36bfe66b9c p154's restricted sum: the condition is centred, the prime stands beside"""
    op = _sum(100.0)
    gs = [op, _g("′", 114.5, 105.0, 7.0, 2.0, tex=r"\prime", name="prime")] + _row("jk", 107.0, 85.0) + [_g("x", 120.0)]
    tex = S.to_tex(gs)
    assert tex is not None and "prime" in tex and "jk" in tex.replace(" ", "")


def test_a_subscript_beside_the_operator_is_nolimits():
    r"""held-out 0111016 p7 sets `\lim_{\Delta L \to 0}` with its condition at the right of `lim`; written plain, a
    display set it under the operator (the judge: `\rightarrow 0` 0.7 em to the left). Beside it is `\nolimits`."""
    gs = [_sum(100.0)] + _row("n", 117.0, 103.0) + [_g("x", 124.0)]
    tex = S.to_tex(gs).replace(" ", "")
    assert tex.startswith(r"\sum\nolimits_{n}"), tex


def test_nolimits_leaves_every_inline_formula():
    r"""inline a subscript is beside by TeX's own default: `\nolimits` goes, and stays in a display"""
    out = {"pages": [{"lines": [{"text": r"see $\sum\nolimits_{i} a_{i}$ and $x$", "text_display": ""},
                                {"text": "\\[\n\\lim\\nolimits_{x\\to0} f\n\\]"}]}]}
    D._inline_nolimits_out(out)
    assert [ln["text"] for ln in out["pages"][0]["lines"]] == [r"see $\sum_{i} a_{i}$ and $x$",
                                                                "\\[\n\\lim\\nolimits_{x\\to0} f\n\\]"]
