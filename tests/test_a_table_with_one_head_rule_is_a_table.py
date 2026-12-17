r"""A table whose one rule stands under its head, captioned below, is a table.

REVTeX sets `head \\ \hline rows` and the caption `TABLE I:` under it: 0802.3344's tables I-III (pp. 9-10). No band of
two rules, no column rule, and a roman number: every detector passed them and the rows read as prose lines. On p10
the reader also joined the head and three rows into one line across the rule, and the columns stand 4.2 pt apart,
a word space; the columns are where the head's words and the rows start.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

texmap = pytest.importorskip("pdfreader.texmap")
dm = pytest.importorskip("pdfreader.docmodel_six")
pm = pytest.importorskip("pdfreader.project_mmd")

_W, _Z = 4.4, 8.97          # an advance and the size of 0802.3344's table


def _glyphs(text, x, base, tag):
    out, k = [], 0
    for ch in text:
        if ch == " ":
            x += 2.5
            continue
        out.append(dm.GlyphNode(id=f"{tag}{k}", page=1, rect=(x, base - 2.2, x + _W, base + 6.7), text=ch,
                                cid=ord(ch), glyphname=ch, fontname="ABCDEF+CMR9", family="text-cm", size=_Z,
                                tex=texmap.TexToken(ch, "atom", None, "corpus"), matrix=(_Z, 0, 0, _Z, x, base)))
        x += _W
        k += 1
    return out


def _line(tag, *runs):
    gs = [g for n, (text, x, base) in enumerate(runs) for g in _glyphs(text, x, base, f"{tag}{n}-")]
    return dm.LineNode(id=tag, page=1, rect=(min(g.rect[0] for g in gs), min(g.rect[1] for g in gs),
                                            max(g.rect[2] for g in gs), max(g.rect[3] for g in gs)),
                       type="text", glyphs=gs)


_RULE = (183.5, 729.1, 432.7, 729.6)
_COL = 276.0


def _page(joined=False):
    head = [("symmetry operation", 185.5, 732.6), ("implied conditions", _COL, 732.6)]
    rows = [[("symmetry along x", 185.5, 721.8), ("a=b", _COL, 721.8)],
            [("c=d", _COL, 711.4)],
            [("rotation by z", 185.5, 701.0), ("e=f", _COL, 701.0)],
            [("g=h", _COL, 690.6)]]
    if joined:                  # the reader's one line across the rule: the head and two rows
        lines = [_line("j", *head, *rows[0], *rows[1])] + [_line(f"r{k}", *r) for k, r in enumerate(rows[2:])]
    else:
        lines = [_line("h", *head)] + [_line(f"r{k}", *r) for k, r in enumerate(rows)]
    lines.append(_line("cap", ("TABLE I: Symmetry operations used.", 220.0, 668.0)))
    return dm.PageNode(page=1, rect=(0, 0, 612, 792), lines=lines, page_rules=[_RULE])


def test_a_roman_number_names_a_table():
    assert pm._caption_of(_line("c", ("TABLE III: Symmetry operations.", 100.0, 600.0))) == {"label": "table",
                                                                                               "number": "III"}


def test_the_head_rule_and_its_caption_make_a_table():
    regions = pm.table_regions(_page())
    assert len(regions) == 1
    t = regions[0]
    assert t["caption"] == {"label": "table", "number": "I"} and len(t["lines"]) == 5
    assert [round(x) for x in t["col_starts"]] == [276]


def test_a_line_joined_across_the_rule_gives_its_rows_back():
    page = _page(joined=True)
    t = pm.table_regions(page)[0]
    cells = {(c["row"], c["col"]): "".join(g.text for g in sorted(c["glyphs"], key=lambda g: g.rect[0]))
             for c in pm.table_cells(page, t)}
    assert cells == {(0, 0): "symmetryoperation", (0, 1): "impliedconditions",
                     (1, 0): "symmetryalongx", (1, 1): "a=b", (2, 1): "c=d",
                     (3, 0): "rotationbyz", (3, 1): "e=f", (4, 1): "g=h"}
