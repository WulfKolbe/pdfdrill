r"""MnSymbol's `circle` and `congruent` have their TeX.

None of them had a label (glyphdrill4-49's census: lib:104845e1e023 p70 and p73, lib:4333fb33b38b p51), so their lines
stayed raw text. `circle` is the half-em ring, as wide as MnSymbol's `blackcircle` (`\bullet`), 0.48 em at 9.96 pt:
`\circ`, not `\bigcirc`. And cmsy's `coproduct` (char 113, 0.75 em) is the binary sign `\amalg`, not cmex's `\coprod`.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

texmap = pytest.importorskip("pdfreader.texmap")

_MN = "ABCDEF+MnSymbol10"


def _tex(glyph, font=_MN, cid=0):
    return texmap.project(texmap.family_of(font), glyph, cid, font)


def test_the_ring_is_circ():
    assert _tex("circle").latex == r"\circ"


def test_congruent_is_cong():
    assert _tex("congruent").latex == r"\cong"


def test_cmsys_coproduct_is_the_binary_amalg():
    assert _tex("coproduct", "ABCDEF+CMSY10", 113).latex == r"\amalg"



@pytest.mark.parametrize("uni, name", [("uni23A7", "bracelefttp"), ("uni23A8", "braceleftmid"),
                                       ("uni23A9", "braceleftbt"), ("uni23AA", "braceex"),
                                       ("uni23AB", "bracerighttp"), ("uni23AC", "bracerightmid"),
                                       ("uni23AD", "bracerightbt")])
def test_a_brace_piece_by_its_unicode_name_is_the_tex_piece(uni, name):
    # MnSymbol names its brace pieces by code point; read as TeX's pieces, a `cases` brace's stack is found
    # (`docmodel_six._mark_brace_stacks`) and each piece is a fragment, not an unread glyph
    assert texmap.BRACE_PIECES_UNI[uni] == name
    assert _tex(name).kind == "fragment"
