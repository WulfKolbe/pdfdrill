r"""The index before a letter that has its own right index is the letter's: `_{1}F_{1}`, `_{2}F_{1}`.

lib:265db6b0a169 p110 came out `\dfrac{1}{\Gamma(c)}_{1}F_{1}`, the index set against the fraction. Told by position:
it stands off the sign before it and against the letter after it.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfreader import docmodel_six as dm  # noqa: E402
from pdfreader import structure  # noqa: E402
from pdfreader import texmap as T  # noqa: E402


def _g(t, x, w=6.0, y=100.0, size=10.0, font="CMMI10", name=None):
    fam = T.family_of(font)
    return dm.GlyphNode(id=f"{t}{x}", page=1, rect=(x, y - 2, x + w, y + 8), text=t, cid=ord(t), glyphname=name or t,
                        fontname="A+" + font, family=fam, size=size, tex=T.project(fam, name or t, ord(t), font),
                        matrix=(1, 0, 0, 1, x, y), stream=1, upright=True)


def _low(x, y=98.5):
    return _g("1", x, 4.0, y, 7.0, "CMR7", "one")


def _tex(*glyphs):
    """the formula without the white written between its parts"""
    return re.sub(r"\\[ ,:;!]|\s", "", structure.to_tex(list(glyphs), []))


def test_an_index_off_the_sign_before_it_is_the_next_letters():
    assert _tex(_g("x", 0), _low(8), _g("F", 12.5), _low(18.5)) == "x{}_{1}F_{1}"


def test_one_against_its_base_stays():
    assert _tex(_g("x", 0), _low(6), _g("F", 10.5), _low(16.5)) == "x_{1}F_{1}"


def test_a_letter_without_an_index_of_its_own_takes_none():
    assert _tex(_g("x", 0), _low(8), _g("F", 12.5)) == "x_{1}F"


def test_one_far_from_the_letter_stays():
    assert _tex(_g("x", 0), _low(8), _g("F", 16), _low(22)).startswith("x_{1}")


def test_a_raised_one_waits_for_more_white_than_a_slanted_letter_leaves():
    slanted = _tex(_g("x", 0), _low(7.5, 104), _g("F", 12), _low(18))
    assert slanted == "x^{1}F_{1}"
    assert _tex(_g("x", 0), _low(10, 104), _g("F", 14.5), _low(20.5)) == "x{}^{1}F_{1}"
