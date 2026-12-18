r"""An upright letter of a Unicode maths font is `\mathrm`, and a run of them is one word.

Unicode maths fonts (Latin Modern Math ..) keep their italic letters at U+1D44E ..; `\symup{rechts}` sets the plain
ASCII letters. Each read as a bare letter, so `B_{\symup{rechts}}` came out `B_{rechts}`: italic."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")

_FONT = "BXEXLS+LatinModernMath-Regular"


def _glyph(text, latex):
    return dm.GlyphNode(id="g0", page=1, rect=(0.0, 0.0, 5.0, 7.0), text=text, cid=989, glyphname=None,
                        fontname=_FONT, family="unicode-math", size=10.0,
                        tex=texmap.TexToken(latex, "atom", None, "unicode"), matrix=(10, 0, 0, 10, 0, 0))


def test_an_ascii_letter_of_the_maths_font_is_upright():
    assert dm.glyph_latex(_glyph("r", "r")) == r"\mathrm{r}"


def test_an_italic_maths_letter_stays_bare():
    assert dm.glyph_latex(_glyph("\U0001d435", "B")) == "B"


def test_touching_upright_letters_are_one_word():
    assert dm._join_upright(r"B_{\mathrm{r}\mathrm{e}\mathrm{c}\mathrm{h}\mathrm{t}\mathrm{s}}") == r"B_{\mathrm{rechts}}"
    assert dm._join_upright(r"\mathrm{d} x \mathrm{d}y") == r"\mathrm{d} x \mathrm{d}y"
