r"""Vertical rules between column GROUPS cut the table, and the white between the columns of a group still does.

A results table rules off its name column and two groups of three model columns; inside a group the columns stand
apart in white. Cut at its rules alone, each group read as one column of `0.612 0.688 0.721` cells (77 cells -> 37).
Only white ink keeps away from by 0.45 em counts: inside one ruled column, white between a number and its unit is
no column."""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
pm = pytest.importorskip("pdfreader.project_mmd")
texmap = pytest.importorskip("pdfreader.texmap")

SIZE = 9.0
X = [80.0, 150.0, 200.0, 250.0, 310.0, 360.0, 410.0]     # where each column's text starts
RULES_X = [140.0, 300.0]                                  # name | group | group


def _w(text, x0, base):
    x1 = x0 + 4.5 * len(text)
    return dm.GlyphNode(id=f"g{x0}-{base}", page=1, rect=(x0, base - 0.25 * SIZE, x1, base + 0.7 * SIZE), text=text,
                        cid=-1, glyphname=None, fontname="ABCDEF+Times-Roman", family="text", size=SIZE,
                        tex=texmap.TexToken(None, "unknown", None, "none"), matrix=(SIZE, 0, 0, SIZE, x0, base))


def _line(n, words, base):
    gs = [_w(t, a, base) for t, a in words]
    return dm.LineNode(id=f"l{n}", page=1, type="text", glyphs=gs,
                       rect=(gs[0].rect[0], gs[0].rect[1], gs[-1].rect[2], gs[0].rect[3]))


def _page(wide_head=False):
    top, y = 700.0, 690.0
    heads = [("M%d" % k, x) for k, x in enumerate(X[1:])]
    if wide_head:      # a head word wider than its column, across the gutter to its right: a spanning cell
        heads[1] = ("NDCGNDCGNDC", X[2])
    lines = [_line(0, [("Bench", X[0])] + heads, y)]
    head = y - 6.0
    for r in range(10):
        y -= 12.0
        lines.append(_line(r + 1, [("Set%d" % r, X[0])] + [("0.%d%d%d" % (r, k, k) , x) for k, x in enumerate(X[1:])],
                           y))
    bottom = y - 6.0
    rules = [(75.0, top - 0.3, 440.0, top + 0.3), (75.0, head - 0.3, 440.0, head + 0.3),
             (75.0, bottom - 0.3, 440.0, bottom + 0.3)]
    rules += [(x, bottom, x + 0.4, top) for x in RULES_X]
    return SimpleNamespace(lines=lines, page_rules=rules, rect=(0.0, 0.0, 595.0, 842.0), page=1, diagrams=[])


def test_each_column_of_a_group_is_a_column():
    page = _page()
    regions = pm.table_regions(page)
    assert regions, "no table"
    t = max(regions, key=lambda t: len(t["lines"]))
    cells = pm.table_cells(page, t)
    assert max(c["col"] + c.get("col_span", 1) for c in cells) == 7, sorted({c["col"] for c in cells})


def test_a_head_word_across_a_gutter_leaves_it_a_gutter():
    # `NDCG@20` wider than its column, reaching across the white to `MAP@100`: the rows below still have the white
    page = _page(wide_head=True)
    t = max(pm.table_regions(page), key=lambda t: len(t["lines"]))
    cells = pm.table_cells(page, t)
    assert max(c["col"] + c.get("col_span", 1) for c in cells) == 7, sorted({c["col"] for c in cells})
