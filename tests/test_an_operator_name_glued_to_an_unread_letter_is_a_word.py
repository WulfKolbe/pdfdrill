r"""An operator name glued to a letter is part of a word, even a letter not read yet.

lib:6f8e6028000c p2 sets `Köln` in a bitmap font without ToUnicode: the `ö` arrives
as `(cid:246)` and is read only later, so the guard that keeps `supp` and `muslim`
whole did not see a letter in front of `ln`, and the line read `Kö $\ln$`. The
guard now asks what the glyph will be read as. A glyph that stays unread (U+FFFD)
is no letter: lib:091ad0a64004 p129's `ft\textsuperscript{3}\,min^{-1}` has its sign
unread, and counted a letter it glued `min` into a word (`ft�min ${}^{-1}$`)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import docmodel_six as dm
from pdfreader.texmap import TexToken


def _g(ch, x, name=None):
    return dm.GlyphNode(id=f"g{x}", page=1, rect=(x, 100.0, x + 5.0, 110.0),
                        text=ch, cid=-1, glyphname=name or ch,
                        fontname="unknown", family="text", size=10.0,
                        tex=TexToken(None, "unknown", None, "none"),
                        matrix=(1, 0, 0, 1, x, 100.0))


def test_koeln_keeps_its_ln():
    out = dm._merge_operator_names([_g("K", 0), _g("(cid:246)", 5, "a246"),
                                    _g("l", 10), _g("n", 15)])
    assert [g.text for g in out] == ["K", "(cid:246)", "l", "n"]


def test_an_unread_sign_before_the_name_makes_no_word():
    out = dm._merge_operator_names([_g("f", 0), _g("t", 5), _g("(cid:999)", 10, "x999"),
                                    _g("m", 15), _g("i", 20), _g("n", 25)])
    assert out[-1].text == r"\min"


def test_ln_alone_is_still_the_operator():
    out = dm._merge_operator_names([_g("l", 0), _g("n", 5), _g("x", 30)])
    assert out[0].text == r"\ln"
