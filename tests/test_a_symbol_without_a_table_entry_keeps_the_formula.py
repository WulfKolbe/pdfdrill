r"""One symbol no glyph table covers refused its whole formula, and the fallback
sets every index on the baseline (2004.05631 p52 `\rho V = UD2U\dagger`).
Its character names it."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import docmodel_six as dm
from pdfreader import structure as st
from pdfreader import texmap
from pdfreader.texmap import TexToken


def _g(text, x, base=100.0, size=10.0, font="CMMI10", family="math-italic",
       name=None, latex="=", kind="atom", w=5.0):
    return dm.GlyphNode(
        id=f"g{x}", page=1, rect=(x, base - 0.2 * size, x + w, base + 0.8 * size),
        text=text, cid=0, glyphname=name or text, fontname=font, family=family,
        size=size, tex=TexToken(text if latex == "=" else latex, kind, None, "t"),
        matrix=(1, 0, 0, 1, x, base))


def _unknown(text, name, font, family, x=0.0, **k):
    return _g(text, x, font=font, family=family, name=name, latex=None, kind="unknown", **k)


@pytest.mark.parametrize("text,name,font,family,tex", [
    ("†", "dagger", "ABCDEF+URWPalladioL-Roma", "text", r"\dagger"),
    ("○", "circle", "ABCDEF+MnSymbol10", "math-symbol", r"\circ"),
    ("≅", "congruent", "ABCDEF+MnSymbol10", "math-symbol", r"\cong"),
    ("⟨", "uni27E8", "ABCDEF+MnSymbol7", "math-symbol", r"\langle"),
    ("⊠", "uni22A0", "ABCDEF+MnSymbol10", "math-symbol", r"\boxtimes"),
    ("∐", "coproduct", "ABCDEF+CMSY10", "math-symbol", r"\amalg"),
    ("∐", "coproduct", "ABCDEF+MnSymbol10", "math-symbol", r"\coprod"),
])
def test_the_character_names_the_symbol(text, name, font, family, tex):
    assert dm.glyph_latex(_unknown(text, name, font, family)) == tex


@pytest.mark.parametrize("text,name", [
    ("√", "radical"),          # needs its argument
    ("⎜", "parenleftex"),      # a piece of a delimiter
    ("≅", None),               # no name: the character is the encoding's accident
    ("(cid:15)", "x"),
])
def test_what_is_not_a_whole_symbol_is_still_refused(text, name):
    g = _unknown(text, name, "ABCDEF+MnSymbol10", "math-symbol")
    g.glyphname = name
    assert dm.glyph_latex(g) is None


def test_the_indices_beside_it_stay_indices():
    """`U^{\\dagger} D^{2}` with Palladio's dagger"""
    row = [_g("U", 0.0), _unknown("†", "dagger", "X+URWPalladioL-Roma", "text",
                                  x=5.2, base=104.0, size=7.0, w=3.0),
           _g("D", 9.0), _g("2", 14.2, base=104.0, size=7.0, font="CMR7", w=3.0)]
    assert st.to_tex(row, []).replace(" ", "") == r"U^{\dagger}D^{2}"


def test_the_amssymb_operators_space_themselves():
    assert texmap.atom_class(r"\boxtimes") == "Bin"
    assert texmap.atom_class(r"\subsetneq") == "Rel"


@pytest.mark.parametrize("name,tex,kind,display", [
    ("integral", r"\int", "bigop", False),
    ("summation.disp", r"\sum", "bigop", True),
    ("uni2210", r"\coprod", "bigop", False),
    ("uni2210.disp", r"\coprod", "bigop", True),
    ("uni2210.small", r"\amalg", "atom", False),
    ("uni2295.big.disp", r"\bigoplus", "bigop", True),
])
def test_mnsymbols_big_operators_are_operators(name, tex, kind, display):
    """2002.06055 p88: the limits of a `uni2210.disp` were scripts of their neighbours"""
    tok = texmap.project("math-symbol", name, 80, "DPXRAV+MnSymbol10")
    assert (tok.latex, tok.kind) == (tex, kind)
    assert texmap.takes_limits(tex, name) is display
    if kind == "bigop":
        assert texmap.may_take_limits(tex, name) is (name != "integral")


def test_another_fonts_summation_is_not_mnsymbols():
    assert texmap.project("math-symbol", "summation", 80, "ABCDEF+Other10").kind != "bigop"


def test_an_integral_below_its_row_is_in_the_row():
    """2002.06055 p321 `(\\int \\xi)(A`: MnSymbol sets the integral 0.21 em under its row;
    it was a line of its own, and the row kept a gap"""
    tok = texmap.project("math-symbol", "integral", 82, "DPXRAV+MnSymbol10")
    op = _g("\u222b", 14.5, base=97.9, font="DPXRAV+MnSymbol10", family="math-symbol",
            name="integral", w=4.6)
    op.tex = tok
    row = [_g("(", 10.0, font="VQMJDP+MnSymbol10", family="math-symbol", name="parenleft", w=4.0),
           op, _g("x", 20.8), _g(")", 26.9, font="VQMJDP+MnSymbol10", family="math-symbol",
                                 name="parenright", w=4.0)]
    assert st.to_tex(row, []).replace(" ", "") == r"(\intx)"


@pytest.mark.parametrize("name,tex", [
    ("parenleft", "("), ("parenleft.alt1", r"\bigl("), ("parenright.alt2", r"\Bigr)"),
    ("bracketleft.alt4", r"\Biggl["), ("braceright.alt1", r"\bigr\}"), ("slash.left.alt2", r"\Big/"),
])
def test_mnsymbols_alternates_are_sizes(name, tex):
    assert texmap.project("math-symbol", name, 1, "VQMJDP+MnSymbol10").latex == tex


def test_an_alternate_of_another_font_is_a_design():
    assert texmap.project("math-symbol", "parenright.alt1", 1, "ABCDEF+Other10").latex == ")"


class _Line:
    def __init__(self, *glyphs):
        self.glyphs = glyphs


@pytest.mark.parametrize("font,name,text,want", [
    ("X+MnSymbol10", "integral", r"\[ \int \xi \]", r"\[ {\textstyle\int} \xi \]"),
    ("X+MnSymbol10", "integral", r"$\int \xi$", r"$\int \xi$"),                  # inline: text size already
    ("X+MnSymbol10", "integral", r"\[ \int_{0}^{1} x \]", r"\[ \int_{0}^{1} x \]"),
    ("X+MnSymbol10", "integral.disp", r"\[ \int \xi \]", r"\[ \int \xi \]"),
    ("CMEX10", "integraldisplay", r"\[ \int \xi \]", r"\[ \int \xi \]"),
])
def test_a_small_integral_in_a_display_stays_small(font, name, text, want):
    """2002.06055 p321: judged 0.0938 with the display integral, 0.0000 with this"""
    g = _g("\u222b", 0.0, font=font, family="math-symbol", name=name)
    g.tex = TexToken(r"\int", "bigop", None, "t")
    assert dm._text_cut_integrals(_Line(g), text) == want
