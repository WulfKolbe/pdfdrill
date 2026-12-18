r"""A matrix between fences built taller than \Bigg is a `pmatrix`.

No single glyph reaches past \Bigg (3.0 em), so a fence drawn taller is built from pieces to the content's height --
what `\left(..\right)` and `pmatrix` do. Written `\Biggl(\begin{matrix}..`, the rendered fence stood a line short of
the page's 3x3 rotation matrices. A fence one glyph draws keeps the page's own size
(test_a_matrix_keeps_the_page_s_bracket_size). And the pmatrix's parentheses count as the row's signs: counted lost,
the whole display fell back to flat text."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
S = pytest.importorskip("pdfreader.structure")
from pdfreader.texmap import TexToken  # noqa: E402


def _g(i, text, latex, kind, rect, base, size=10.0, family="math-italic"):
    return dm.GlyphNode(id=f"g{i}", page=1, rect=rect, text=text, cid=-1, glyphname=None, fontname="ABCDEF+CMR10",
                        family=family, size=size, tex=TexToken(latex, kind, None, "corpus"),
                        matrix=(size, 0, 0, size, rect[0], base))


def _matrix(fence_em):
    mid, h = 100.0, fence_em * 10.0
    gl = [_g(0, "(", r"\Biggl(", "delimiter", (0, mid - h / 2, 6, mid + h / 2), mid - 3, family="math-extension"),
          _g(9, ")", r"\Biggr)", "delimiter", (40, mid - h / 2, 46, mid + h / 2), mid - 3, family="math-extension")]
    k = 1
    for base, row in ((105.0, "12"), (91.0, "34")):
        for j, c in enumerate(row):
            x = 12 + 18 * j
            gl.append(_g(k, c, c, "atom", (x, base, x + 5, base + 7), base))
            k += 1
    return sorted(gl, key=lambda g: g.rect[0])


def _flat(s):
    return "".join(s.split())


def test_a_built_fence_is_a_pmatrix():
    tex = S.to_tex(_matrix(4.5), [])
    assert _flat(tex) == _flat(r"\begin{pmatrix}1 & 2 \\ 3 & 4\end{pmatrix}"), tex
    assert not S.lost_signs(_matrix(4.5), tex)


def test_a_fence_one_glyph_draws_keeps_its_size():
    tex = S.to_tex(_matrix(2.5), [])
    assert _flat(tex) == _flat(r"\Biggl(\begin{matrix}1 & 2 \\ 3 & 4\end{matrix}\Biggr)"), tex
