r"""
`\pmb` prints its argument three times, a fraction of its width apart: lib:265db6b0a169 p110 read `n\!n\!n\,=\,0\!0\!0`
under its sum, and the wide limit pushed the fraction behind it to the right. Real pairs stay pairs.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

D = pytest.importorskip("pdfreader.docmodel_six")
from pdfreader.texmap import TexToken, UNKNOWN


def _g(ch, x, stream, w=5.0, y=100.0, font="X+Times-Roman", family="text", size=10.0, tex=UNKNOWN):
    return D.GlyphNode(id=f"g{stream}", page=1, rect=(x, y, x + w, y + 7.0), text=ch, cid=0, glyphname=ch, fontname=font,
                       family=family, size=size, tex=tex, matrix=(size, 0, 0, size, x, y), stream=stream)


def _maths(ch, x, stream, w=5.0, y=100.0):
    return _g(ch, x, stream, w, y, "X+CMMI10", "math-italic", tex=TexToken(ch, "atom", None, "corpus"))


def test_three_prints_are_one_bold_sign():
    (g,) = D._one_of_each_print([_maths("n", 100.0, 1), _maths("n", 100.2, 2, y=100.2), _maths("n", 100.4, 3)])
    assert g.tex.latex == r"\pmb{n}"


def test_a_word_of_the_text_is_bold_by_its_font():
    """each letter twice, or the whole word and then again"""
    for order in ((1, 2, 3, 4), (1, 5, 2, 6)):
        out = D._one_of_each_print([_g("a", 100.0, order[0]), _g("a", 100.25, order[1]), _g("b", 105.0, order[2]), _g("b", 105.25, order[3])])
        assert [(g.text, g.fontname) for g in out] == [("a", "X+Times-Roman,Bold"), ("b", "X+Times-Roman,Bold")]


def test_a_bold_font_is_not_made_bolder():
    (g,) = D._one_of_each_print([_g("a", 100.0, 1, font="X+Times-Bold"), _g("a", 100.25, 2, font="X+Times-Bold")])
    assert g.fontname == "X+Times-Bold"


def test_two_prints_at_one_place_are_one_plain_sign():
    """lib:2ffb2566c9f4 p78: the `y` of `J_{y}^{3}`"""
    (g,) = D._one_of_each_print([_g("y", 100.0, 1), _g("y", 100.0, 9)])
    assert g.fontname == "X+Times-Roman"


@pytest.mark.parametrize("ch,w,step", [("l", 2.8, 2.8), ("|", 2.8, 2.8), ("'", 3.3, 3.3), ("∫", 6.0, 3.0), (".", 2.8, 2.8), ("⊥", 7.8, 1.1)])
def test_a_real_pair_stays_a_pair(ch, w, step):
    """`ll`, `||`, `''`, `\\int\\int`, dots, and the closest one printed: `\\perp\\!\\!\\!\\perp` (1903.04829 p5), 0.14 apart"""
    pair = [_maths(ch, 100.0, 1, w), _maths(ch, 100.0 + step, 2, w)]
    assert D._one_of_each_print(pair) == pair


def test_the_pieces_of_a_tall_bracket_stay():
    """they share their baseline and x, not their place"""
    pieces = [_maths("(", 100.0, 1, y=100.0), _maths("(", 100.0, 2, y=118.0)]
    assert D._one_of_each_print(pieces) == pieces


def test_two_texts_over_each_other_stay():
    """2310.08579 p4: `a good` over another line whose `a` lies there by chance"""
    two = [_g("a", 100.0, 1), _g("a", 100.2, 900)]
    assert D._one_of_each_print(two) == two
    two = [_g("a", 100.0, 1), _g("b", 105.0, 2), _g("a", 100.2, 900), _g("c", 105.2, 901)]
    assert D._one_of_each_print(two) == two
