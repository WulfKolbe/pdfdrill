r"""OML's code 39 is the loopy phi, `\varphi`, whatever the font calls it.

cmmi names it `phi1`; newtxmath's Libertine maths italic names it `phi`, in Unicode's sense (U+03C6). Read by its name
it was `\phi`, the stroked form the page does not draw. Code 30, OML's `\phi`, keeps its name."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")


def _g(name, cid, family="text", font="ABCDEF+LinLibertineI"):
    return dm.GlyphNode(id="g", page=1, rect=(0, 0, 5, 7), text="φ", cid=cid, glyphname=name, fontname=font,
                        family=family, size=10.0, tex=texmap.project(family, name, cid, font),
                        matrix=(10, 0, 0, 10, 0, 0))


@pytest.mark.parametrize("name, cid, family, font, want", [
    ("phi", 39, "text", "ABCDEF+LinLibertineI", r"\varphi"),
    ("phi", 39, "math-italic", "ABCDEF+LinLibertineI", r"\varphi"),
    ("phi1", 39, "math-italic", "ABCDEF+CMMI10", r"\varphi"),
    ("phi", 30, "math-italic", "ABCDEF+CMMI10", r"\phi"),
])
def test_the_code_decides(name, cid, family, font, want):
    assert dm.glyph_latex(_g(name, cid, family, font)) == want
