"""A listing's lines are a range in reading order; a page that sets source beside what it typesets has the other
column's lines inside that range. Only the listing's own lines are code: the ones it counted, the ones in its box,
and the ones set mostly in a monospace face. A formula beside it stays a formula."""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import project_mmd as pm


def _g(text, font):
    return NS(text=text, fontname=font)


def _ln(i, rect, font):
    return NS(id=f"l{i}", rect=rect, glyphs=[_g(c, font) for c in "abcd"])


MONO, MATHS = "ABCDEF+DejaVuSansMono", "ABCDEF+CMMI10"


def _page(lst_ids, rect):
    lines = [_ln(0, (50, 100, 300, 110), MONO),        # source, left column
             _ln(1, (400, 101, 600, 112), MATHS),      # the typeset formula beside it
             _ln(2, (50, 120, 300, 130), MONO),
             _ln(3, (50, 300, 300, 310), MONO)]        # source further down, outside the listing's box
    lst = NS(line_start=0, line_end=3, ids=lst_ids, rect=rect)
    return NS(lines=lines, listings=[lst])


def test_the_formula_beside_a_listing_is_not_code(monkeypatch):
    monkeypatch.setattr(pm, "table_regions", lambda page: [])
    rows = pm._listing_rows(_page({"l0", "l2"}, (48, 98, 302, 132)))
    assert sorted(rows) == [0, 2, 3]


def test_a_listing_that_records_neither_its_lines_nor_its_box_takes_the_range(monkeypatch):
    monkeypatch.setattr(pm, "table_regions", lambda page: [])
    assert sorted(pm._listing_rows(_page(set(), None))) == [0, 1, 2, 3]
