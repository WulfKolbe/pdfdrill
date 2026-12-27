"""Edge cases of the sweep, the search and the window that pair equation
numbers with formulas, by the kinds of the code doctrine (2026-12-26): none,
one, all equal; a number exactly on a box edge; one box inside another; the
same input reversed and shuffled; both sides of the row-edge threshold.
All content here is invented.
"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from docmodel.modules.equation import (  # noqa: E402
    MAX_BAND_NUMBERS, NEAR_NUMBERS, _near_numbers, _owners, _rows_named)


def _f(y0, y1, x0=100, x1=500, column=None):
    return ((float(y0), float(y1)), object(), {"region": {"top_left_x": x0, "width": x1 - x0},
                                               "column": column})


def _n(y, name, x0=900, column=None):
    return (float(y), name, name, (float(x0), float(x0) + 40), column)


def _named(owned, formulas):
    return {k: sorted(n[1] for n in v) for k, v in owned.items()}


def test_no_formula_or_no_number_owns_nothing():
    assert _owners([], [_n(10, "a")]) == {}
    assert _owners([_f(0, 100)], []) == {}


def test_a_number_on_the_box_edge_is_inside_and_just_outside_is_not():
    fs = [_f(100, 200)]
    assert _named(_owners(fs, [_n(100, "top"), _n(200, "bottom")]), fs) == {0: ["bottom", "top"]}
    assert _owners(fs, [_n(99.9, "above"), _n(200.1, "below")]) == {}


def test_a_box_inside_another_gives_the_number_to_the_nearer_across():
    fs = [_f(0, 1000, 100, 300), _f(400, 600, 600, 850)]
    assert _named(_owners(fs, [_n(500, "x", x0=900)]), fs) == {1: ["x"]}


def test_equal_boxes_give_the_number_to_the_first_in_reading_order():
    fs = [_f(100, 200), _f(100, 200)]
    assert _named(_owners(fs, [_n(150, "x")]), fs) == {0: ["x"]}


def test_order_of_the_input_does_not_change_the_owners():
    rnd = random.Random(7)
    fs = [_f(100 * i, 100 * i + 80, column=1 + i % 2) for i in range(12)]
    ns = [_n(100 * i + 40, f"n{i}", column=1 + i % 2) for i in range(12)]
    want = {id(fs[k][1]): v for k, v in _named(_owners(fs, ns), fs).items()}
    for _ in range(5):
        sh = ns[:]
        rnd.shuffle(sh)
        got = _owners(fs, sh[::-1])
        assert {id(fs[k][1]): sorted(n[1] for n in v) for k, v in got.items()} == want


def test_the_window_holds_the_band_and_near_numbers_each_side():
    nums = [_n(y, str(y)) for y in range(0, 2000, 100)]
    ys = [n[0] for n in nums]
    got = [n[1] for n in _near_numbers(nums, ys, 1000.0, (950.0, 1150.0))]
    assert got == [str(y) for y in range(1000 - 100 * NEAR_NUMBERS, 1200 + 100 * NEAR_NUMBERS, 100)]
    assert _near_numbers([], [], 5.0, (0.0, 10.0)) == []
    assert [n[1] for n in _near_numbers(nums, ys, 0.0, None)] == [str(y) for y in range(0, 100 * (NEAR_NUMBERS + 1), 100)]


def test_rows_named_both_sides_of_the_edge_threshold():
    # four equal rows of 100 from 0: the edge guard is 10
    assert _rows_named([50.0, 250.0], 0.0, 400.0, [1.0] * 4) == [0, 2]
    assert _rows_named([110.5, 250.0], 0.0, 400.0, [1.0] * 4) == [1, 2]
    assert _rows_named([109.5, 250.0], 0.0, 400.0, [1.0] * 4) is None
    assert _rows_named([0.0, 250.0], 0.0, 400.0, [1.0] * 4) is None        # on the top edge
    assert _rows_named([250.0, 150.0], 0.0, 400.0, [1.0] * 4) is None      # out of order
    assert _rows_named([250.0, 260.0], 0.0, 400.0, [1.0] * 4) is None      # one row twice


def test_a_band_holding_more_than_the_bound_keeps_half_on_each_side_of_its_centre():
    k = MAX_BAND_NUMBERS
    nums = [_n(y, str(y)) for y in range(0, 10 * (3 * k), 10)]        # 3k numbers, all in the band
    ys = [n[0] for n in nums]
    for centre in (0.0, 10.0 * k * 1.5, 10.0 * (3 * k - 1)):         # top edge, middle, bottom edge
        got = _near_numbers(nums, ys, centre, (0.0, 10.0 * 3 * k))
        assert len(got) <= k + 2 * NEAR_NUMBERS
        assert any(n[0] == centre for n in got), centre
    exact = [_n(y, str(y)) for y in range(0, 10 * k, 10)]               # exactly the bound: all kept
    assert len(_near_numbers(exact, [n[0] for n in exact], 5.0, (0.0, 10.0 * k))) == k
