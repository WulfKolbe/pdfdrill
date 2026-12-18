r"""A grid whose body rows draw only their column strokes is one table, cut at its column rules.

A station list ruled as a grid: a rule over and under its head, then 40 rows that draw only 16 pt column strokes,
end to end, and a closing rule 650 pt further down. The band of horizontal rules stopped at the head (the closing
rule was more than a quarter page away), and the table was its head alone. And four right-hand columns that hold a
page number in one row of five ran their gutters together and read as one column; the rules draw all of them."""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
pm = pytest.importorskip("pdfreader.project_mmd")
texmap = pytest.importorskip("pdfreader.texmap")

SIZE = 7.0
COLS = [28.4, 78.9, 168.7, 258.5, 286.6, 353.9, 421.3, 457.8, 488.6, 516.7, 542.0, 572.9]


def _w(text, x0, x1, base):
    return dm.GlyphNode(id=f"g{x0}-{base}", page=1, rect=(x0, base - 0.25 * SIZE, x1, base + 0.7 * SIZE), text=text,
                        cid=-1, glyphname=None, fontname="ABCDEF+Arial", family="text", size=SIZE,
                        tex=texmap.TexToken(None, "unknown", None, "none"), matrix=(SIZE, 0, 0, SIZE, x0, base))


def _line(n, words, base):
    gs = [_w(t, a, a + 4.0 * len(t), base) for t, a in words]
    return dm.LineNode(id=f"l{n}", page=1, type="text", glyphs=gs,
                       rect=(gs[0].rect[0], gs[0].rect[1], gs[-1].rect[2], gs[0].rect[3]))


def _page():
    rules, lines = [], []
    # head: two rules, the column numbers between them
    for y in (779.9, 742.1):
        for a, b in zip(COLS, COLS[1:]):
            rules.append((a + 0.4, y - 0.35, b - 0.4, y + 0.35))
    for x in COLS:                             # the head's own column strokes
        rules.append((x, 742.8, x + 0.71, 779.8))
    lines.append(_line(0, [(str(k + 1), a + 3.0) for k, a in enumerate(COLS[:-1])], 750.0))
    # body: 40 rows, column strokes only; text in the first six columns, a page number in one of the last five
    y = 742.0
    for r in range(40):
        lo = y - 16.0
        for x in COLS:
            rules.append((x, lo, x + 0.71, y))
        words = [("6100%d" % r, 31.0), ("Ort%d" % r, 82.0), ("Fluss", 172.0), ("NI", 261.0), ("Amt", 290.0),
                 ("Stelle", 357.0)]
        k = 6 + r % 5
        words.append((str(100 + r), COLS[k] + 3.0))
        lines.append(_line(r + 1, words, lo + 5.0))
        y = lo
    for a, b in zip(COLS, COLS[1:]):           # the closing rule
        rules.append((a + 0.4, y - 0.35, b - 0.4, y + 0.35))
    return SimpleNamespace(lines=lines, page_rules=rules, rect=(0.0, 0.0, 595.0, 842.0), page=1, diagrams=[])


def test_the_column_rules_join_head_and_closing_rule():
    page = _page()
    regions = pm.table_regions(page)
    assert regions, "no table"
    big = max(regions, key=lambda t: len(t["lines"]))
    assert len(big["lines"]) >= 40, [len(t["lines"]) for t in regions]


def test_each_ruled_column_is_a_column():
    page = _page()
    big = max(pm.table_regions(page), key=lambda t: len(t["lines"]))
    cells = pm.table_cells(page, big)
    assert max(c["col"] + c.get("col_span", 1) for c in cells) == 11
