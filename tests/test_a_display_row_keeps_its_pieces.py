r"""Two ways one display row lost its pieces (lib:bdac87f1694c p50, (3.58)).

* `_split_local_columns` cut the row where its base row is empty under
  `d`'s subscripts, because only WIDE rows make a band and the script row
  was not wide;
* pass 733 left `d^{i'j'*}`'s subscript as a line of its own, because the
  `*` before it had already moved to `d`'s row (`_followed_row`).
"""
from types import SimpleNamespace

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


def _g(x0, x1, base, size=10.0, stream=-1):
    return SimpleNamespace(rect=(x0, base, x1, base + size), baseline=base,
                           size=size, stream=stream, text="x")


def _row(spans, base, size=10.0):
    return [_g(a, b, base, size) for a, b in spans]


PAGE = (0, 0, 440, 660)


def _band(with_scripts, prose=False):
    # three wide rows, one of them the display row with a 14 pt hole at
    # 150-164 that only the subscripts' row covers
    def holed(x0):
        return [(a, a + 8) for a in range(x0, 375, 10)
                if a + 8 <= 149 or a >= 165]
    rows = [_row(holed(55), 300), _row(holed(60), 286),
            _row([(59 + 5 * i, 63 + 5 * i) for i in range(18)]
                 + [(165 + 5 * i, 169 + 5 * i) for i in range(44)], 272)]
    if with_scripts:
        rows.append(_row([(149 + 3 * i, 151 + 3 * i) for i in range(5)], 269, 7.0))
    if prose:
        # a narrow line of words across the gap: text from a column, which
        # must not close the gutter (lib:025faeafae2f p153)
        words = _row([(140 + 3 * i, 143 + 3 * i) for i in range(10)], 279)
        for g, ch in zip(words, "andtosubst"):
            g.text = ch
        rows.append(words)
    return rows


def test_a_script_row_in_the_band_keeps_the_display_row_whole():
    rows = _band(with_scripts=True)
    assert len(dm._split_local_columns(rows, PAGE)) == len(rows)


def test_without_it_the_hole_is_a_column_gap():
    rows = _band(with_scripts=False)
    assert len(dm._split_local_columns(rows, PAGE)) > len(rows)


def test_a_line_of_words_does_not_close_the_gap():
    rows = _band(with_scripts=False, prose=True)
    assert len(dm._split_local_columns(rows, PAGE)) > len(rows)


def _streams():
    d = _g(192.4, 197.4, 210.9, 10.0, 1198)       # the base, on the row
    star = _g(208.2, 211.8, 215.0, 7.0, 1203)     # its last superscript
    m = _g(197.4, 202.4, 208.2, 7.0, 1204)        # the subscript run
    groups = [[d, star], [], [m]]                 # `*` moved to d's row
    idx = sorted([(1198, 0), (1203, 1), (1204, 2)])
    at = {1198: d, 1203: star, 1204: m}
    return groups, idx, at


def test_a_subscript_follows_its_moved_superscript_to_the_base_row():
    groups, idx, at = _streams()
    assert dm._followed_row(1, idx, at, groups, 1, 10.0) == 0


def test_no_base_ending_where_the_run_begins_no_follow():
    groups, idx, at = _streams()
    groups[0][0] = _g(170.0, 175.0, 210.9, 10.0, 1198)   # base far left
    assert dm._followed_row(1, idx, at, groups, 1, 10.0) == 1


def test_a_predecessor_level_with_the_run_is_not_followed():
    groups, idx, at = _streams()
    at[1203] = groups[0][1] = _g(208.2, 211.8, 208.5, 7.0, 1203)
    assert dm._followed_row(1, idx, at, groups, 1, 10.0) == 1


def test_a_staggered_subscript_follows_its_superscript_to_the_base_row():
    # 0903.2087 p8 (T-0181 born-0009): `\Gamma^a{}_{i_1 i_2}` sets the
    # subscript AFTER the superscript, so the run begins where `a` ends and
    # the base ends where `a` begins
    G = _g(300.0, 307.0, 210.9, 10.0, 400)
    a = _g(307.2, 311.0, 215.0, 7.0, 401)
    i = _g(311.2, 313.5, 208.2, 7.0, 402)
    groups = [[G, a], [], [i]]
    idx = sorted([(400, 0), (401, 1), (402, 2)])
    at = {400: G, 401: a, 402: i}
    assert dm._followed_row(1, idx, at, groups, 1, 10.0) == 0


def test_a_run_far_right_of_the_superscript_is_not_staggered():
    G = _g(300.0, 307.0, 210.9, 10.0, 400)
    a = _g(307.2, 311.0, 215.0, 7.0, 401)
    i = _g(320.0, 322.5, 208.2, 7.0, 402)
    groups = [[G, a], [], [i]]
    idx = sorted([(400, 0), (401, 1), (402, 2)])
    at = {400: G, 401: a, 402: i}
    assert dm._followed_row(1, idx, at, groups, 1, 10.0) == 1
