r"""lib:92cd92d46beb p20 sets `\bigl[ l_1 \; 0 \\ l_2 \; l_3 \bigr]` with its
columns 3.3 pt apart at 10 pt (0.33 em), below the 0.35 em column gap, and it
was read as one column. Between 0.30 and 0.35 em a gap is a column only where
every row has ink on both sides of it; a relation's 0.28 em never is."""
from types import SimpleNamespace as G

import pytest

st = pytest.importorskip("pdfreader.structure")


def _g(x0, x1):
    return G(rect=(x0, 0.0, x1, 1.0))


def test_the_tight_matrix_on_92cd_p20_has_two_columns():
    # measured glyph boxes: l_1 | 0 over l_2 | l_3
    top = [_g(331.5, 334.4), _g(334.4, 338.4), _g(342.9, 347.9)]
    bottom = [_g(331.5, 334.4), _g(334.4, 338.4), _g(341.7, 344.7), _g(344.7, 348.6)]
    cuts = st._matrix_columns([top, bottom], 10.0)
    assert len(cuts) == 1 and 338.4 < cuts[0] < 341.7


def test_a_tight_gap_in_one_row_only_is_no_column():
    # `a \; b` on the top row; the bottom row has nothing right of the gap
    top = [_g(0.0, 5.0), _g(8.2, 13.0)]
    bottom = [_g(0.0, 5.0)]
    assert st._matrix_columns([top, bottom], 10.0) == []


def test_a_relation_space_is_no_column():
    top = [_g(0.0, 5.0), _g(7.8, 15.5), _g(18.3, 23.0)]      # a = b, 0.28 em
    bottom = [_g(0.0, 5.0), _g(7.8, 15.5), _g(18.3, 23.0)]
    assert st._matrix_columns([top, bottom], 10.0) == []
