r"""The order of a tensor's indices is content: `h_{b}{}^{\mu}`, not `h_{b}^{\mu}`.

arxiv.1510.06699 p12 (42), eqlists T1: the subscript `b` ends where the
superscript `\mu` begins. Written `_{b}^{\mu}` the two are set one above the
other. Its `{\cal T^\ast}^a` sets `a` on a base that already has a
superscript, 0.84 pt over the `\ast`; the pass refused that superscript as
no single row and the whole display came out flat, `hb\mu hc\nu T\ast a\mu\nu`.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
st = pytest.importorskip("pdfreader.structure")
texmap = pytest.importorskip("pdfreader.texmap")


def _g(t, x0, x1, base, size=9.96, latex=None, font="A+CMMI10", fam="math-italic"):
    return dm.GlyphNode(id="g%s%.1f" % (t, x0), page=1, rect=(x0, base - 0.25 * size, x1, base + 0.75 * size),
                        text=t, cid=0, glyphname=None, fontname=font, family=fam, size=size,
                        tex=texmap.TexToken(latex or t, "atom", None, "corpus"), matrix=(size, 0, 0, size, x0, base))


def _s(t, x0, x1, base, latex=None):
    return _g(t, x0, x1, base, 6.97, latex, "A+CMMI7")


def test_a_superscript_after_the_subscript_comes_after_it():
    row = [_g("h", 98.4, 104.1, 564.36), _s("b", 104.2, 107.7, 562.92), _s("µ", 108.1, 113.0, 568.8, r"\mu")]
    assert st.to_tex(row) == r"h_{b}{}^{\mu}"


def test_a_subscript_after_the_superscript_comes_after_it():
    row = [_g("b", 100, 104.3, 564.36), _s("a", 104.4, 108.7, 568.8), _s("ν", 109.2, 113.2, 562.92, r"\nu")]
    assert st.to_tex(row) == r"b^{a}{}_{\nu}"


def test_stacked_scripts_stay_stacked():
    # the superscript of an italic letter starts its italic correction further right (`V`: 0.22 em)
    row = [_g("V", 100, 105.8, 564.36), _s("i", 105.8, 108.7, 562.0), _s("2", 108.0, 112.0, 568.8)]
    assert st.to_tex(row) == "V_{i}^{2}"


def test_a_superscript_on_a_base_that_has_one():
    row = [_g("T", 60.1, 65.5, 564.36), _s("∗", 68.2, 72.2, 568.44, r"\ast"), _s("a", 72.7, 77.0, 569.28),
           _s("b", 77.5, 81.0, 562.92), _s("c", 81.0, 84.6, 562.92)]
    assert st.to_tex(row) == r"{T^{\ast}}^{a}{}_{bc}"


def test_a_text_fraction_beside_the_next_terms_small_index_is_a_tfrac():
    r"""(48): `\tfrac{1}{2}{}^{0}A`: the fraction's nearest neighbour is the small `0`."""
    bar = dm.RuleNode(id="r", page=1, rect=(440.6, 398.9, 444.7, 399.3), role="fraction")
    num, den = _s("1", 440.6, 444.6, 400.3), _s("2", 440.6, 444.6, 392.9)
    line = [_g("a", 420.0, 425.0, 396.4), num, den, _s("0", 446.2, 450.2, 400.8), _g("A", 450.5, 458.0, 396.4)]
    assert r"\tfrac{1}{2}" in st.to_tex(line, [bar])


def test_a_fraction_in_a_script_is_no_tfrac():
    bar = dm.RuleNode(id="r", page=1, rect=(425.6, 402.9, 429.0, 403.2), role="fraction")
    num, den = _s("1", 425.6, 429.0, 404.4), _s("2", 425.6, 429.0, 399.2)
    assert "tfrac" not in (st.to_tex([_g("e", 420, 425, 396.4), num, den, _s("t", 429.4, 432.0, 400.6)], [bar]) or "")
