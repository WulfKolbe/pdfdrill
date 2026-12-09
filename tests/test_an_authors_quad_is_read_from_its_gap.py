r"""Judge inkdrill 4ae59b6 measures horizontal spacing in displays (state 161), and ours lost a step
of 1 em wherever the author wrote `\quad`: `, \mathbf{I}...` for `,\quad \mathbf{I}...` (held-out
lib:5ff8fa17ee85 p6, lib:fe3928259845 p4). The measured gap was in the line's record (1.11 em after
the comma: the quad plus TeX's thin space after punctuation); `math_space` turned every gap of 0.08
em or more into one blank.

The gap is measured from where the previous part ENDS, scripts included. From its base glyph, the
subscript of `\mathbf{I}_{oa}` was counted as space, and a `\quad` band put one before every `=`
that follows a subscripted symbol (p6: 17 -> 34 spacing flags, formulas 11 -> 8 of 21)."""
import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
st = pytest.importorskip("pdfreader.structure")
texmap = pytest.importorskip("pdfreader.texmap")
_N = [0]


def _g(text, x0, x1, base, latex, kind="atom", size=10.0, family="math-italic"):
    _N[0] += 1
    h = 0.8 * size
    return dm.GlyphNode(
        id="q%d" % _N[0], page=1, rect=(x0, base - 0.2 * size, x1, base + h),
        text=text, cid=0, glyphname=None, fontname="X+CMMI10", family=family,
        size=size, tex=texmap.TexToken(latex, kind, None, "corpus"),
        matrix=(size, 0, 0, size, x0, base))


def test_the_bands_name_the_authors_spaces():
    m = texmap.math_space
    assert (m(-0.167), m(0.0), m(0.278), m(0.556)) == (r"\!", "", " ", " ")
    assert m(1.11) == r"\quad" and m(2.05) == r"\qquad"
    assert m(3.4).startswith(r"\hspace{")


def test_a_quad_after_a_comma_and_none_after_a_subscript():
    # I_{oa} = x ,\quad J  -- the `=` is 0.27 em after the subscript's end, 1.17 em after the I's
    row = [_g("I", 100.0, 106.0, 500.0, "I"),
           _g("o", 106.3, 110.5, 497.0, "o", size=7.0),
           _g("a", 110.6, 115.0, 497.0, "a", size=7.0),
           _g("=", 117.7, 125.5, 500.0, "=", "relation", family="text"),
           _g("x", 128.3, 133.5, 500.0, "x"),
           _g(",", 133.9, 136.0, 500.0, ",", "punct", family="math-italic"),
           _g("J", 147.1, 153.0, 500.0, "J")]
    tex = st.to_tex(row, [])
    assert tex is not None
    assert tex.count(r"\quad") == 1, tex
    assert r",\quad" in tex.replace(" ", ""), tex
    assert r"_{oa}=" in tex.replace(" ", ""), tex
