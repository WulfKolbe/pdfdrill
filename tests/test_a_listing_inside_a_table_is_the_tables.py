"""A block of monospace rows inside a table is the table's, not a listing.

A table that sets attribute names in a typewriter face beside plain numbers
and words, without rules, holds enough monospace glyphs on a grid to pass for a
listing; typed `code`, every row rendered whole in typewriter, its plain
numbers and words with it. The table's regions are bands cut at its row breaks,
so a block of rows straddles two of them.
"""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import project_mmd as pm


def _page(rows):
    lines = [NS(rect=r) for r in rows]
    lst = NS(line_start=0, line_end=len(lines) - 1)
    return NS(lines=lines, listings=[lst])


_ROWS = [(96, 525, 359, 532), (257, 518, 301, 523), (96, 507, 309, 513)]


def test_rows_inside_the_tables_bands_are_not_code(monkeypatch):
    monkeypatch.setattr(pm, "table_regions", lambda page: [
        {"rect": (94, 516, 421, 679)}, {"rect": (94, 270, 421, 514)}])
    assert pm._listing_rows(_page(_ROWS)) == {}


def test_a_listing_with_no_table_around_it_stays_code(monkeypatch):
    monkeypatch.setattr(pm, "table_regions", lambda page: [])
    assert sorted(pm._listing_rows(_page(_ROWS))) == [0, 1, 2]


def test_a_listing_reaching_out_of_the_table_stays_code(monkeypatch):
    monkeypatch.setattr(pm, "table_regions", lambda page: [
        NS(rect=(94, 516, 421, 679))])
    assert sorted(pm._listing_rows(_page(_ROWS))) == [0, 1, 2]
