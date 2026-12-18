r"""An angle bracket in text is the mathematical one, U+27E8/U+27E9.

The glyph list names `angleleft`/`angleright` U+2329/U+232A, and fonts map them to the CJK U+3008/U+3009. Written
as they come, they set wide with the CJK spacing where the page draws ⟨ ⟩."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")


def _g(text):
    return dm.GlyphNode(id="g", page=1, rect=(0, 0, 5, 10), text=text, cid=-1, glyphname=None,
                        fontname="ABCDEF+Times-Roman", family="text", size=10.0,
                        tex=texmap.TexToken(None, "unknown", None, "none"), matrix=(10, 0, 0, 10, 0, 0))


@pytest.mark.parametrize("cp, want", [(0x3008, 0x27E8), (0x3009, 0x27E9), (0x2329, 0x27E8), (0x232A, 0x27E9),
                                      (0x27E9, 0x27E9)])
def test_the_angle_bracket(cp, want):
    assert dm._glyph_text(_g(chr(cp))) == chr(want)


def test_other_text_is_untouched():
    assert dm._glyph_text(_g("a")) == "a"
