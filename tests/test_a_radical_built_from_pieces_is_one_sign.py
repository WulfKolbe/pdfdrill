r"""A radical TeX builds from cmex pieces is one `\sqrt` sign, not one per piece.

lib:2d611ad54ec4 p7 sets a tall radical from `radicaltp`, four `radicalvertex` and `radicalbt` (CMEX7, one
column); each piece projects `\sqrt`, and the line read `\sqrt{}\sqrt{}\sqrt{}\sqrt{}\sqrt{}\sqrt..`. The boxes
below are that page's."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")

_PIECES = [("radicaltp", 118, (210.6, 611.5, 218.9, 618.5)), ("radicalvertex", 117, (210.6, 607.7, 218.9, 614.7)),
           ("radicalvertex", 117, (210.6, 603.5, 218.9, 610.5)), ("radicalvertex", 117, (210.6, 599.3, 218.9, 606.3)),
           ("radicalvertex", 117, (210.6, 595.1, 218.9, 602.1)), ("radicalbt", 116, (210.6, 591.0, 218.9, 597.9))]


def _glyph(k, name, cid, rect):
    return dm.GlyphNode(id=f"g{k}", page=1, rect=rect, text="", cid=cid, glyphname=name, fontname="BGXOHL+CMEX7",
                        family="math-extension", size=6.97,
                        tex=texmap.project("math-extension", name, cid, "BGXOHL+CMEX7"),
                        matrix=(6.97, 0, 0, 6.97, rect[0], rect[3]))


def test_the_pieces_are_one_sign_over_the_column():
    gs = [_glyph(k, *p) for k, p in enumerate(_PIECES)]
    sigma = _glyph(9, "summationtext", 80, (222.0, 600.0, 230.0, 610.0))
    out = dm._built_radicals(gs + [sigma])
    assert [g.glyphname for g in out] == ["radicaltp", "summationtext"]
    assert out[0].tex.latex == r"\sqrt"
    assert out[0].rect == (210.6, 591.0, 218.9, 618.5)


def test_a_radical_of_one_piece_is_untouched():
    gs = [_glyph(0, "radicalBig", 113, (289.2, 541.0, 297.0, 548.0))]
    assert dm._built_radicals(gs) == gs
