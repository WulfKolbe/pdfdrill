r"""Rows standing in a pair of fences built taller than \Bigg fold into one row only where they make a matrix.

A matrix set in parentheses built from pieces kept each of its rows a row of its own, the fences with the bottom one:
`$\Biggl(\:i$ 0 0 $\Biggr)$`. Folding them made the matrix. But rows the matrix pass cannot build read in x order once
folded, every row's glyphs interleaved (`xx1211\boldsymbol{Y}\boldsymbol{Y}` from a block matrix): there the rows
stay apart."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
from pdfreader.texmap import TexToken  # noqa: E402


def _g(i, text, latex, kind, rect, base, family="math-italic"):
    return dm.GlyphNode(id=f"g{i}", page=1, rect=rect, text=text, cid=-1, glyphname=None, fontname="ABCDEF+CMR10",
                        family=family, size=10.0, tex=TexToken(latex, kind, None, "corpus"),
                        matrix=(10.0, 0, 0, 10.0, rect[0], base))


def _groups(unbuildable: bool):
    top, mid, bot = 115.0, 100.0, 85.0
    fences = [_g(0, "(", r"\Biggl(", "delimiter", (20, 82, 26, 126), bot, "math-extension"),
              _g(1, ")", r"\Biggr)", "delimiter", (60, 82, 66, 126), bot, "math-extension")]
    rows = {top: [], mid: [_g(2, "=", "=", "atom", (5, mid, 13, mid + 7), mid)], bot: list(fences)}
    k = 3
    for base, entries in ((top, "12"), (mid, "34"), (bot, "56")):
        for j, c in enumerate(entries):
            x = 30 + 18 * j
            rows[base].append(_g(k, c, c, "atom", (x, base, x + 5, base + 7), base))
            k += 1
    if unbuildable:
        rows[mid][-1] = _g(k, "?", None, "unknown", rows[mid][-1].rect, mid, "math-symbol")
    return [rows[top], rows[mid], rows[bot]]


def test_a_matrix_s_rows_fold():
    groups = _groups(False)
    dm._fold_tall_fence_rows(groups, 10.0)
    assert sum(1 for g in groups if g) == 1


def test_rows_that_make_no_matrix_stay_apart():
    groups = _groups(True)
    dm._fold_tall_fence_rows(groups, 10.0)
    assert sum(1 for g in groups if g) == 3
