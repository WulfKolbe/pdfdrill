r"""A box with a rule of its own width through its middle is a table, not a
frame. lib:2023a78eb00d p262 rules its table rows 12 pt apart (under 1.5 em),
so each rule paired with the one two rows down; every such "frame" held two
rows of displays and `_box_framed_displays` set them as one boxed `aligned`
block."""
from types import SimpleNamespace as R

import pytest

listings = pytest.importorskip("pdfreader.listings")


def _h(y, x0=105.6, x1=398.9):
    return R(rect=(x0, y, x1, y + 0.4))


def test_table_rows_twelve_points_apart_make_no_frame():
    # p262's rules, measured: rows 12 pt apart
    rules = [_h(298.0 - 12.0 * i) for i in range(9)]
    assert listings.frames(rules, 10.0) == []


def test_a_listing_frame_is_still_found():
    rules = [_h(700.0, 52.9, 559.1), _h(660.0, 52.9, 559.1)]
    assert listings.frames(rules, 10.0) == [(52.9, 660.0, 559.1, 700.4)]
