r"""
Rows are formed by baseline, so the subscript of one display row and the limit of the next can stand on one level.
1408.0838 p9's `p_{Y,\Theta\mid X,Z}` lost its subscript to the `\sum` a row below, and that its limit to the next row.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

D = pytest.importorskip("pdfreader.docmodel_six")
from pdfreader import structure as S
from pdfreader.texmap import TexToken

N = [0]


def _g(ch, x, y=100.0, size=10.0, w=None, stream=None, kind="atom", tex=None, name=None, ink=None, family="math-italic"):
    N[0] += 1
    w = w if w is not None else 0.5 * size
    return D.GlyphNode(id=f"g{N[0]}", page=1, rect=(x, y, x + w, y + 0.7 * size), text=ch, cid=0, glyphname=name or ch,
                       fontname="X+CMMI10", family=family, size=size, tex=TexToken(tex or ch, kind, None, "corpus"),
                       matrix=(size, 0, 0, size, x, y), stream=stream if stream is not None else N[0], ink=ink)


def _sum(x, y=107.0):
    return _g("X", x, y, 10.0, 14.0, kind="bigop", tex=r"\sum", name="summationdisplay", ink=(x, y - 13, x + 14.0, y + 1))


def _t(group):
    return "".join(g.text for g in sorted(group, key=lambda g: g.rect[0]))


def test_a_subscript_returns_to_its_letter():
    p, y, z, q = _g("p", 100.0), _g("Y", 105.0, 97.5, 7.0), _g("Z", 108.5, 97.5, 7.0), _g("q", 113.0)
    other = _g("a", 130.0, 80.0)
    groups = [[p, q], [other, y, z]]
    D._scripts_to_their_rows(groups)
    assert [_t(g) for g in groups] == ["pYZq", "a"]


def test_a_script_of_a_script_goes_with_it():
    """0711.0273 p6's `e^{iS^R[g]}`: the `R` stands 0.78 em over the `e`, the `[` again at the first level"""
    e, s = _g("e", 100.0), _g("S", 105.0, 104.0, 7.0)
    r, b = _g("R", 108.5, 107.0, 5.0), _g("[", 111.0, 104.0, 7.0)
    groups = [[e], [s, r, b, _g("k", 150.0, 106.0)]]
    D._scripts_to_their_rows(groups)
    assert [_t(g) for g in groups] == ["eSR[", "k"]


def test_a_centred_limit_goes_to_its_operator_and_is_mathematics():
    op = _sum(100.0)
    lim = [_g(c, 96.5 + 3.5 * i, 85.0, 7.0, family="text") for i, c in enumerate("causal")]
    groups = [[op, _g("x", 118.0)], lim + [_g("k", 60.0, 84.0)]]
    D._scripts_to_their_rows(groups)
    assert len(groups[0]) == 8 and _t(groups[1]) == "k"
    assert all(g.limit for g in lim)


def test_a_small_word_after_a_space_is_no_script():
    groups = [[_g("p", 100.0)], [_g("a", 108.0, 97.0, 7.0)]]
    D._scripts_to_their_rows(groups)
    assert [_t(g) for g in groups] == ["p", "a"]


def test_a_page_without_a_printing_order_is_left_alone():
    groups = [[_g("p", 100.0, stream=-1)], [_g("Y", 105.0, 97.5, 7.0, stream=-1)]]
    D._scripts_to_their_rows(groups)
    assert [_t(g) for g in groups] == ["p", "Y"]


def test_words_of_two_limit_rows_are_not_mixed():
    r"""`\sum_{\text{causal} \atop \text{space}}`: joined by x the rows gave `sp`, `ac`"""
    word = lambda t, y: [_g(c, 107.0 - 1.25 * len(t) + 2.5 * i, y, 5.0, family="text", tex=None) for i, c in enumerate(t)]
    gs = [_sum(100.0)] + word("causal", 86.0) + word("space", 79.0) + [_g("x", 115.0)]
    tex = S.to_tex(gs).replace(" ", "")
    assert "causal" in tex and "space" in tex and r"\atop" in tex


def test_a_lowered_sign_at_the_smallest_size_is_a_subscript():
    gs = [_g("g", 92.0, size=6.0, w=4.0), _g("h", 96.0, size=6.0, w=4.0), _g("G", 100.0, size=6.0, w=4.5), _g("a", 104.5, 98.0, 6.0, 4.0), _g("N", 108.5, 98.0, 6.0, 5.0)]
    assert S.to_tex(gs).replace(" ", "") == "ghG_{aN}"


def test_a_bracket_or_an_unread_accent_has_no_subscript_of_its_own_size():
    """s42256-022-00556-7 p2's `(\\tau D`, lib:5a5c76391c9c p4's hat, which the PDF calls an Ethiopic sign"""
    for ch in "(መ":
        gs = [_g("g", 96.0, size=6.0, w=4.0), _g(ch, 100.0, size=6.0, w=4.5), _g("f", 104.5, 98.0, 6.0, 4.0)]
        assert "_" not in (S.to_tex(gs) or ""), ch


def test_the_first_call_moves_limits_only():
    """lib:58cb38b964dd p265: scripts moved before the fractions were built took their fractions apart"""
    op, lim = _sum(100.0), [_g("k", 105.0, 85.0, 7.0)]
    p, y = _g("p", 118.0), _g("Y", 123.0, 97.5, 7.0)
    groups = [[op, p], [y, *lim, _g("b", 60.0, 84.0)]]
    D._scripts_to_their_rows(groups, scripts=False)
    assert [_t(g) for g in groups] == ["Xkp", "bY"]
    D._scripts_to_their_rows(groups)
    assert [_t(g) for g in groups] == ["XkpY", "b"]


def test_a_thin_space_inside_an_exponent_does_not_end_it():
    r"""lib:bdac87f1694c p50's `\chi^{i^{\prime}\,j^{\prime}\ast}`: the `j` follows the prime after 0.3 em"""
    chi, i, pr = _g("c", 100.0), _g("i", 105.0, 104.0, 7.0, 3.0), _g("'", 108.0, 106.5, 5.0, 1.5)
    j, o = _g("j", 112.3, 104.0, 7.0, 3.0), _g("D", 105.0, 97.0, 7.0, 4.0)
    groups = [[chi], [i, pr, j, _g("k", 160.0, 106.0)], [o]]
    D._scripts_to_their_rows(groups)
    assert sorted(_t(groups[0])) == sorted("ci'jD") and _t(groups[1]) == "k"


def test_a_sum_of_the_extension_font_hangs_from_its_reference_point():
    r"""lib:fe3928259845 p4's `\sum_{j=0}^{m_{i}-1}`: without its ink the sum's top was put 0.4 em too high"""
    over = [_g("m", 105.0, 110.0, 7.0, 4.0)]
    op = _g("X", 100.0, 107.0, 10.0, 14.0, kind="bigop", tex=r"\sum", name="summationdisplay", family="math-extension")
    under = [_g("j", 101.0, 85.0, 7.0, 4.0), _g("=", 105.0, 85.0, 7.0, 4.0), _g("0", 109.0, 85.0, 7.0, 4.0)]
    got = S._centred_limits([op, *over, *under], [0])[0]
    assert [len(rows) for rows in got] == [1, 1]


def test_a_digit_at_the_smallest_size_is_a_subscript():
    r"""sigma26-090 p28's `\sum_{\mathbf{x}\in D_{n_{0}}}`: `n` and `0` are both 6 pt, the digit from a text font"""
    gs = [_g("g", 92.0, size=6.0, w=4.0), _g("h", 96.0, size=6.0, w=4.0), _g("n", 100.0, size=6.0, w=4.5), _g("0", 104.5, 98.0, 6.0, 4.0, family="text")]
    assert S.to_tex(gs).replace(" ", "") == "ghn_{0}"


def test_a_row_of_blanks_does_not_stay_behind():
    p, y, blank = _g("p", 100.0), _g("Y", 105.0, 97.5, 7.0), _g(" ", 130.0, 97.5, 7.0)
    blank.tex = TexToken(None, "unknown", None, "corpus")
    groups = [[p], [y, blank]]
    D._scripts_to_their_rows(groups)
    assert groups[1] == [] and _t(groups[0]).strip() == "pY"
