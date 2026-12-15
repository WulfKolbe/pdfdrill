r"""A Word formula's brackets: Symbol builds a tall `[` from a top and a bottom piece, and sets its parentheses a
little larger than the letters beside them (held-out lib:4333fb33b38b p51, (2.11)). The pieces had no map and
cut the formula into prose spans; the parentheses made their neighbours look like scripts. Both refused the
formula, and it fell back to flat text with every subscript gone.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")
_N = [0]


def _g(ch, name, x0, w, size, base, font="ABCDEF+Times-Italic", top=None, bottom=None):
    _N[0] += 1
    return dm.GlyphNode(id="g%d" % _N[0], page=1,
                        rect=(x0, base - 0.2 * size if bottom is None else bottom, x0 + w,
                              base + 0.8 * size if top is None else top),
                        text=ch, cid=0, glyphname=name, fontname=font, family="text", size=size,
                        tex=texmap.UNKNOWN, matrix=(size, 0, 0, size, x0, base))


def test_a_pieces_column_is_one_sized_delimiter():
    tp = _g("", "bracketlefttp", 79.7, 3.8, 10.0, 328.4, font="ABCDEF+Symbol", bottom=325.5, top=335.5)
    bt = _g("", "bracketleftbt", 79.7, 3.8, 10.0, 325.8, font="ABCDEF+Symbol", bottom=322.9, top=332.9)
    u = _g("u", "u", 87.3, 5.0, 10.0, 328.7)
    out = dm._merge_extenders([tp, bt, u])
    delim = [g for g in out if g.tex.kind == "delimiter"]
    assert len(out) == 2 and len(delim) == 1
    assert delim[0].tex.latex == r"\bigl["
    assert delim[0].rect[1] == 322.9 and delim[0].rect[3] == 335.5
    assert delim[0].is_math


def test_a_cmex_fragment_is_left_to_structure():
    tp = _g("", "parenlefttp", 79.7, 3.8, 10.0, 328.4, font="ABCDEF+CMEX10")
    tp.tex = texmap.TexToken(None, "fragment", None, "corpus")
    assert dm._merge_extenders([tp])[0].tex.kind == "fragment"


def _line(gs):
    return dm.LineNode(id="l", page=1, rect=(min(g.rect[0] for g in gs), min(g.rect[1] for g in gs),
                                             max(g.rect[2] for g in gs), max(g.rect[3] for g in gs)),
                       type="formula", glyphs=gs)


def test_a_symbol_bracket_a_little_larger_than_its_row_takes_its_size():
    gs = [_g("(", "parenleft", 83.6, 3.3, 11.6, 328.6, font="ABCDEF+Symbol"), _g("u", "u", 87.3, 5.0, 10.0, 328.7),
          _g("+", "plus", 94.1, 5.5, 10.0, 328.7, font="ABCDEF+Symbol"), _g("S", "S", 101.5, 5.0, 10.0, 328.7),
          _g(")", "parenright", 117.3, 3.3, 11.6, 328.6, font="ABCDEF+Symbol")]
    out = dm._brackets_at_their_row_size(_line(gs)).glyphs
    assert [g.size for g in out] == [10.0] * 5


def test_a_bracket_of_a_larger_maths_font_keeps_its_size():
    """Chats-5 p6 sets its maths at 13.1 pt beside 10.9 pt text: the brackets are the maths' own"""
    gs = ([_g(c, c, 50.0 + 6 * k, 5.0, 10.9, 305.1, font="ABCDEF+Text") for k, c in enumerate("Seifur")]
          + [_g("f", "f", 90.0, 5.0, 13.1, 305.1, font="ABCDEF+Symbol"),
             _g("(", "parenleft", 96.0, 3.3, 13.1, 305.1, font="ABCDEF+Symbol"),
             _g("a", "a", 100.0, 5.0, 13.1, 305.1, font="ABCDEF+Symbol"),
             _g(")", "parenright", 106.0, 3.3, 13.1, 305.1, font="ABCDEF+Symbol")]
          + [_g(c, c, 120.0 + 6 * k, 5.0, 10.9, 305.1, font="ABCDEF+Text") for k, c in enumerate("alleab")])
    out = dm._brackets_at_their_row_size(_line(gs)).glyphs
    assert [g.size for g in out if g.text in "()"] == [13.1, 13.1]
