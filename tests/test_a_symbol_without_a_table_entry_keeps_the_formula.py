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
