r"""lib:58cb38b964dd p265: `\equiv \binom{j}{e_0+e_1} \frac{..}{..} + \dots`.

The row's baseline is voted by its full-size glyphs outside any sized pair.
The fraction beside the binomial put more glyphs on its numerator's baseline
than the row had on its own, the vote fell there -- the binomial's `j` sits
on it -- and the binomial was refused for "sitting on the row". A fraction's
parts no longer vote."""
import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
st = pytest.importorskip("pdfreader.structure")
texmap = pytest.importorskip("pdfreader.texmap")
_N = [0]


def _g(text, x0, x1, base, latex, kind="atom", size=10.0, family="math-italic"):
    _N[0] += 1
    return dm.GlyphNode(
        id="b%d" % _N[0], page=1, rect=(x0, base - 2.0, x1, base + 8.0),
        text=text, cid=0, glyphname=None, fontname="X+CMMI10", family=family,
        size=size, tex=texmap.TexToken(latex, kind, None, "corpus"),
        matrix=(size, 0, 0, size, x0, base))


def _rule(x0, x1, y):
    r = dm.RuleNode(id="r%d" % _N[0], page=1, rect=(x0, y, x1, y))
    r.role = "fraction"
    return r


def _row(numerator_letters):
    # baselines as measured: `\equiv` on 595.9, `(` `)` biggl at 610.0, `j`
    # 602.7, `e+f` 589.1, the fraction's numerator on 602.7 and denominator
    # on 588.1; x set closer, as the page's subscripts fill the entries
    gs = [_g("≡", 241.8, 249.5, 595.9, r"\equiv", "relation", family="math-symbol"),
          _g("(", 259.5, 266.8, 610.0, r"\biggl(", "delimiter", family="math-extension"),
          _g("j", 277.0, 281.1, 602.7, "j"),
          _g("e", 266.8, 271.5, 589.1, "e"),
          _g("+", 272.5, 280.2, 589.1, "+", "binop", family="text"),
          _g("f", 281.0, 285.7, 589.1, "f"),
          _g(")", 297.2, 304.6, 610.0, r"\biggr)", "delimiter", family="math-extension")]
    x = 306.0
    for c in numerator_letters:
        gs.append(_g(c, x, x + 5.0, 602.7, c))
        x += 6.0
    gs += [_g("p", 330.0, 335.0, 588.1, "p"), _g("q", 336.0, 341.0, 588.1, "q"),
           _g("+", 430.0, 437.7, 595.9, "+", "binop", family="text"),
           _g("z", 440.0, 445.0, 595.9, "z")]
    return gs, [_rule(305.8, max(x, 342.0), 598.4)]


def test_a_binomial_beside_a_long_numerator_is_read():
    gs, rules = _row("abcdefghkm")          # 10 numerator glyphs > 3 on the row
    out = st.to_tex(gs, rules)
    assert out is not None and r"\begin{matrix}j \\ e + f\end{matrix}" in out
