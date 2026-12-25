"""A tall parenthesis of two extensible pieces folds into the display row it encloses.

mathabx draws a tall ( as a top piece and a bottom piece and no repeat. The bottom piece stands in the display's own
row, so the row is the host itself; and the pieces' boxes, from the font's bounding box, stand above their reference
points, while a TeX piece hangs about 1.8 em below it. The fold found no host, the top pieces stayed a row of their
own, and once named they read as an empty `\\left( \\right)` display. Invented glyphs, the geometry of the case.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import docmodel_six as dm
from pdfreader.texmap import TexToken

SIZE = 10.9
_n = [0]


def _g(name, x0, x1, base, y0, y1, kind="ordinary", text="x", family="math-italic", piecefont="ABCDEF+TeX-mathx10"):
    _n[0] += 1
    return dm.GlyphNode(id=f"g{_n[0]}", page=1, rect=(x0, y0, x1, y1), text=text, cid=0, glyphname=name,
                        fontname=piecefont if kind == "fragment" else "ABCDEF+cmmi10", family=family,
                        size=SIZE, tex=TexToken(None, kind, None, "corpus"), matrix=(1.0, 0.0, 0.0, 1.0, x0, base),
                        upright=True, color=None, stream=_n[0], ink=None, rect_estimated=False)


def _rows(font="ABCDEF+TeX-mathx10"):
    top = [_g("parenlefttp", 147, 157, 299, 296, 310, "fragment", piecefont=font),
           _g("parenrighttp", 485, 493, 299, 296, 310, "fragment", piecefont=font)]
    body = [_g("parenleftbt", 147, 157, 279, 276, 290, "fragment", piecefont=font)]
    body += [_g(c, 160 + 12 * k, 170 + 12 * k, 270, 268, 278) for k, c in enumerate("uvwxyzabcdef")]
    body += [_g("parenrightbt", 485, 495, 279, 276, 290, "fragment", piecefont=font)]
    return [top, body]


def test_the_top_pieces_fold_into_the_row_the_bottom_pieces_stand_in():
    rows = _rows()
    moved = dm._fold_fence_stacks(rows, SIZE)
    assert moved == {0: 1}
    assert rows[0] == [] and sum(g.tex.kind == "fragment" for g in rows[1]) == 4


def test_a_row_of_full_size_glyphs_beside_the_pieces_is_still_not_folded():
    rows = _rows()
    rows[0] += [_g(c, 200 + 12 * k, 210 + 12 * k, 299, 297, 307) for k, c in enumerate("pq")]
    assert dm._fold_fence_stacks(rows, SIZE) == {}


def test_a_row_without_pieces_hosts_the_fold_before_a_row_of_pieces():
    """Tall cmex fences: top pieces in one row; bottom pieces in the next, beside a full-size `MN`; the formula they
    enclose in a third row. The row of the bottom pieces lies nearer the stack's middle, and taken as the host it got
    the top pieces, and the fences were drawn once, around nothing. The formula's row is the host; the row with `MN`
    is a row of its own, and the stack is left as it was."""
    font = "ABCDEF+CMEX10"
    top = [_g("parenlefttp", 147, 157, 262, 259, 273, "fragment", piecefont=font),
           _g("parenrighttp", 485, 493, 262, 259, 273, "fragment", piecefont=font)]
    pieces = [_g("parenleftbt", 147, 157, 279, 276, 290, "fragment", piecefont=font)]
    pieces += [_g(c, 120 + 12 * k, 130 + 12 * k, 279, 277, 287) for k, c in enumerate("MN")]
    pieces += [_g("parenrightbt", 485, 495, 279, 276, 290, "fragment", piecefont=font)]
    body = [_g(c, 160 + 28 * k, 170 + 28 * k, 284, 282, 292) for k, c in enumerate("uvwxyzabcdef")]
    assert dm._fold_fence_stacks([top, pieces, body], SIZE) == {}


def test_a_fraction_beside_the_bottom_pieces_does_not_stop_the_fold():
    """Tall cmex fences of a top and a bottom piece (y up), a formula on a baseline between them, and `M` over `N`,
    a fraction set before the fences, which the grouper gave the bottom pieces' row. A fraction is no line of its
    own: both piece rows fold into the formula's row. Side by side (above) the two letters still stop it."""
    font = "ABCDEF+CMEX10"
    top = [_g("parenlefttp", 186, 196, 135, 129, 140, "fragment", piecefont=font),
           _g("parenrighttp", 504, 514, 135, 129, 140, "fragment", piecefont=font)]
    pieces = [_g("parenleftbt", 186, 196, 116, 112, 127, "fragment", piecefont=font),
              _g("M", 171, 182, 121, 121, 129), _g("N", 172, 181, 106, 104, 114),
              _g("parenrightbt", 504, 514, 116, 112, 127, "fragment", piecefont=font)]
    body = [_g(c, 200 + 26 * k, 210 + 26 * k, 113, 111, 121) for k, c in enumerate("uvwxyzabcdef")]
    rows = [top, pieces, body]
    assert dm._fold_fence_stacks(rows, SIZE) == {0: 2, 1: 2}
    assert rows[0] == [] and rows[1] == [] and len(rows[2]) == 12 + 6
    side = [top, [pieces[0], _g("M", 160, 170, 116, 116, 124), _g("N", 171, 181, 116, 116, 124), pieces[3]], body]
    assert dm._fold_fence_stacks(side, SIZE) == {}


def test_two_fences_one_above_the_other_in_one_column_are_two_stacks():
    """Two displays' tall parentheses at the same x, one display above the other: each fence is its own stack (TeX
    builds it from the bottom piece up to the top piece), so each folds into its own display's row. As one stack,
    stretched by the pieces' hang, both reached for one host and the two matrices broke."""
    font = "ABCDEF+CMEX10"
    def display(base):
        return ([_g("parenlefttp", 147, 157, base + 11, base + 8, base + 20, "fragment", piecefont=font)],
                [_g("parenleftbt", 147, 157, base - 11, base - 14, base - 2, "fragment", piecefont=font)]
                + [_g(c, 160 + 28 * k, 170 + 28 * k, base, base - 2, base + 8) for k, c in enumerate("uvwxyz")])
    t1, b1 = display(380)
    t2, b2 = display(320)
    rows = [t1, b1, t2, b2]
    assert dm._fold_fence_stacks(rows, SIZE) == {0: 1, 2: 3}
