r"""At TeX's smallest script size a script cannot shrink below its base.

sigma26-090 p28's (6.2) sets the exponent's numerator `b^T M^{-1} b` at 6 pt,
and `T` and `-1` at 6 pt too, 2.5 pt up. `_attach_scripts` took any full-size
glyph off the row for structure it does not model and refused the numerator,
so the display read flat."""
import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
st = pytest.importorskip("pdfreader.structure")
texmap = pytest.importorskip("pdfreader.texmap")


def _g(i, text, x0, x1, base, latex, family="math-italic", size=6.0):
    tex = texmap.TexToken(latex, "atom", None, "corpus")
    return dm.GlyphNode(
        id="s%d" % i, page=1, rect=(x0, base - 1.0, x1, base + size - 1.0),
        text=text, cid=0, glyphname=None, fontname="X+CMMI6", family=family,
        size=size, tex=tex, matrix=(size, 0, 0, size, x0, base), stream=i)


def _row(size_of_scripts):
    # measured: M at 236.7, `-1` at 244.3/250.0 raised 2.5 pt, b at 254.2
    return [_g(0, "M", 236.7, 243.6, 125.7, "M"),
            _g(1, "-", 244.3, 250.0, 128.2, "-", "math-symbol", size_of_scripts),
            _g(2, "1", 250.0, 253.7, 128.2, "1", "text", size_of_scripts),
            _g(3, "b", 254.2, 258.8, 125.7, "b")]


def test_a_same_size_superscript_at_six_points_is_a_script():
    tex = st.to_tex(_row(6.0), [])
    assert tex is not None and "M^{" in tex.replace(" ", "")


def test_a_same_size_raised_glyph_at_body_size_is_still_refused():
    rows = [_g(i, g.text, g.rect[0] * 1.8, g.rect[2] * 1.8, g.baseline * 1.0,
               g.tex.latex, g.family, 10.0) for i, g in enumerate(_row(6.0))]
    assert st.SCRIPTSCRIPT_PT < 10.0
    tex = st.to_tex(rows, [])
    assert tex is None or "M^{" not in tex.replace(" ", "")


def test_a_raised_digit_at_six_points_is_a_script():
    # lib:b5bb54d3f554 p163's `\tfrac{1}{k^2}`: a 5.98 pt `2` 1.73 pt
    # (0.29 em) over a 5.98 pt `k`. A raised LETTER that low is the held
    # bdac case and stays refused (test_a_second_level_script_keeps_its_run).
    k = _g(10, "k", 112.2, 115.0, 120.70, "k", size=5.98)
    two = _g(11, "2", 115.2, 118.2, 122.43, "2", "text", 5.98)
    tex = st.to_tex([k, two], [])
    assert tex is not None and "k^{2}" in tex.replace(" ", "")


def test_a_same_size_subscript_lowered_by_teX_s_own_shift_is_a_script():
    # outside lib:e1ccf949d3a6 p7's `T_{\beta_n}`: `\beta` and `n` both 4.98 pt, the `n` 0.996 pt (0.19995 em) lower.
    # Held to exactly 0.2 em, the rule missed it by 0.0003 pt and the whole formula fell to the flat fallback,
    # `(xn\frown t)t\in T\beta n`.
    beta = _g(20, "β", 322.19, 326.12, 651.481, r"\beta", size=4.9813)
    n = _g(21, "n", 326.12, 330.51, 650.485, "n", size=4.9813)
    tex = st.to_tex([beta, n], [])
    assert tex is not None and r"\beta_{n}" in tex.replace(" ", "")
    level = _g(22, "n", 326.12, 330.51, 651.481 - 0.10 * 4.9813, "n", size=4.9813)    # level, not lowered
    tex = st.to_tex([beta, level], [])
    assert tex is None or "_{" not in tex
