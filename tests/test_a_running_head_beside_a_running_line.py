"""A top-band line on the same row as a running line, side by side, and the
outermost row of its band, is page_info too (board 1805.01788 p3: the
left head, the paper's title, appears on too few pages of a three-page
extract for the repeat test; the right head repeats). An index entry on a
row with a bare number is not: the real folio stands further out."""
from types import SimpleNamespace as NS

import pytest

mmd = pytest.importorskip("pdfreader.project_mmd")


def _line(text, x0, base, size=8.0):
    gs, x = [], x0
    for c in text:
        gs.append(NS(text=c, rect=(x, base - 2, x + 4, base + size - 2), baseline=base,
                     size=size, fontname="X+Times", matrix=(size, 0, 0, size, x, base)))
        x += 4.2
    return NS(glyphs=gs, rect=(x0, base - 2, x, base + size - 2), rotated=False)


def _page(n, lines):
    return NS(page=n, rect=(0, 0, 600, 800), lines=lines)


def test_the_title_head_beside_the_venue_head_is_page_info():
    venue = "SIGIR 18, July 8-12, 2018, Ann Arbor, MI, USA"
    pages = [_page(1, [_line(venue, 60, 760), _line("Body text one of the page", 60, 400)]),
             _page(2, [_line("Equity of Attention in Rankings", 60, 760), _line(venue, 360, 760),
                       _line("Body text two of the page", 60, 400)]),
             _page(3, [_line(venue, 60, 760), _line("Body text three of the page", 60, 400)])]
    run = mmd._running_lines(pages)
    assert (2, 0) in run and (2, 1) in run
    assert (2, 2) not in run


def test_an_index_entry_beside_a_bare_number_is_not():
    # bottom band: `33` (left column) and an entry on one row, the folio below
    lines = [_line("33", 60, 90), _line("Generalized Likelihood Ratio Test, 107", 300, 90),
             _line("355", 500, 60)]
    pages = [_page(n, list(lines) if n == 2 else [_line(str(n), 500, 60)]) for n in (1, 2, 3)]
    run = mmd._running_lines(pages)
    assert (2, 1) not in run


def test_alternating_heads_whose_page_number_counts_are_page_info():
    # board 2103.01507 p118: odd and even heads, the number counting up
    pages = [_page(1, [_line("ARNOLD CONJECTURE AND MORAVA THEORY 117", 60, 760),
                       _line("Body text one of the page", 60, 400)]),
             _page(2, [_line("118 M. ABOUZAID AND A.J. BLUMBERG", 60, 760),
                       _line("Body text two of the page", 60, 400)]),
             _page(3, [_line("ARNOLD CONJECTURE AND MORAVA THEORY 119", 60, 760),
                       _line("Body text three of the page", 60, 400)])]
    run = mmd._running_lines(pages)
    assert {(1, 0), (2, 0), (3, 0)} <= run
    assert not {(1, 1), (2, 1), (3, 1)} & run


def test_first_lines_whose_numbers_do_not_count_are_not():
    pages = [_page(n, [_line(t, 60, 760), _line("Body text of the page", 60, 400)])
             for n, t in ((1, "Theorem 4 holds for all n"), (2, "Lemma 9 and its proof"),
                          (3, "Remark 2 on the case p"))]
    assert not mmd._running_lines(pages)
