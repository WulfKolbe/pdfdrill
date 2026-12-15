r"""A hook and an arrow of one size are `\hookrightarrow`, however the float of that size was rounded
(lib:2fc194213cbc p3: the hook at 8.966399999999908, the arrow at 8.966400000000021, written U+FFFD and `\rightarrow`).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
structure = pytest.importorskip("pdfreader.structure")
texmap = pytest.importorskip("pdfreader.texmap")


def _g(name, text, x0, x1, size, font, family, tex):
    return dm.GlyphNode(id=name + str(x0), page=1, rect=(x0, 644.69, x1, 653.66), text=text, cid=0, glyphname=name,
                        fontname=font, family=family, size=size, tex=tex, matrix=(size, 0, 0, size, x0, 646.8))


@pytest.mark.parametrize("hook_size", [8.966399999999908, 8.9664])
def test_the_hook_joins_its_arrow(hook_size):
    gs = [_g("Sigma", "Σ", 370.3, 375.45, 8.9664, "ABC+LinLibertine", "text", texmap.TexToken(r"\Sigma", "atom", None, "corpus")),
          _g("arrowhookleft", "�", 377.96, 380.82, hook_size, "ABC+rtxmi", "math-italic", texmap.UNKNOWN),
          _g("arrowright", "→", 379.52, 388.71, 8.966400000000021, "ABC+txsys", "math-symbol",
             texmap.TexToken(r"\rightarrow", "atom", None, "corpus"))]
    assert structure.to_tex(gs) == r"\Sigma \hookrightarrow"
