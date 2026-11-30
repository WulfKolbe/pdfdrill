"""A page whose row edges never reach 3 votes reads as one column, it does
not stop the reading. The owner's lawrence05a.pdf (34 pages, Ghostscript
8.0) stopped every `pdfdrill glyphlines` with `min() iterable argument is
empty` in _column_edge (glyphdrill4-72): two edge bins, neither with 3 rows."""
from types import SimpleNamespace as NS

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


def _row(x0, n=10):
    return [NS(rect=(x0 + 6 * i, 100, x0 + 6 * i + 5, 110), size=10.0) for i in range(n)]


def test_two_rows_far_apart_give_no_column_and_no_error():
    rows = [_row(60), _row(320)]
    assert dm._column_edge(rows, (0, 0, 600, 800)) is None
