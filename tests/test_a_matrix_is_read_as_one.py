r"""A matrix in big parentheses (held-out lib:a30b60dd1ebb p16, (81)-(89)).

Eight 2x2 matrices in `\biggl( .. \biggr)` came out as
`\mathbf{u}_{A'} = \biggl(_{2} \biggr) = \biggl( \biggr)`: the grouper set
each matrix row on a line of its own (`docmodel_six._absorb_delimited`
joins them), and `structure` refused the rows because their superscripts
made bands of their own, voted the matrix's bottom row the row's baseline,
and had no columns.
"""
from types import SimpleNamespace

import pytest

from pdfreader import structure
from test_structure import g

dm = pytest.importorskip("pdfreader.docmodel_six")


def _matrix_row(x0=0.0):
    # u = ( a^2  c )   on a row at 100; entries at 106 and 94
    #     ( d    e )
    return [g("u", 10, 100, x0),
            g("equal", 10, 100, x0 + 8, family="math-symbol", text="="),
            g("parenleftbigg", 10, 114, x0 + 18, family="math-extension",
              text="("),
            g("a", 10, 106, x0 + 26), g("b", 7.6, 109.6, x0 + 31),
            g("c", 10, 106, x0 + 50),
            g("d", 10, 94, x0 + 26), g("e", 10, 94, x0 + 50),
            g("parenrightbigg", 10, 114, x0 + 60, family="math-extension",
              text=")")]


def test_a_matrix_with_scripts_reads_with_its_columns():
    tex = structure.to_tex(_matrix_row())
    assert tex is not None
    flat = tex.replace(" ", "")
    assert r"\begin{array}{cc}a^{b}&c\\d&e\end{array}" in flat, tex


def test_two_matrices_on_a_row_keep_the_row_baseline():
    row = _matrix_row()
    more = [g("equal", 10, 100, 72, family="math-symbol", text="="),
            g("parenleftbigg", 10, 114, 82, family="math-extension", text="("),
            g("x", 10, 106, 90), g("y", 10, 94, 90), g("z", 10, 94, 96),
            g("parenrightbigg", 10, 114, 104, family="math-extension",
              text=")")]
    tex = structure.to_tex(row + more)
    assert tex is not None and tex.count(r"\begin{array}") == 2, tex


def test_a_block_matrix_whose_rows_do_not_overlap_is_still_a_matrix():
    # lib:f0ffab539f86 p3: `(pI_n ; I_n)`, diagonal blocks
    row = [g("parenleftbigg", 12, 120, 0, family="math-extension", text="("),
           g("p", 12, 110, 8), g("I", 12, 110, 14),
           g("I", 12, 92, 30),
           g("parenrightbigg", 12, 120, 40, family="math-extension",
             text=")")]
    rows = structure._stacked_rows(row[1:-1], 12.0, None)
    assert rows is not None and len(rows) == 2


def _gl(text, x0, base, size=10.0, w=5.0):
    return SimpleNamespace(text=text, rect=(x0, base, x0 + w, base + size),
                           baseline=base, size=size, stream=-1, glyphname=None,
                           tex=SimpleNamespace(kind="atom", latex=text),
                           ink=None)


def _delim(name, x0, base):
    return SimpleNamespace(text="(", rect=(x0, base, x0 + 6, base + 10),
                           baseline=base, size=10.0, stream=-1, glyphname=name,
                           tex=SimpleNamespace(kind="delimiter", latex=r"\biggl("),
                           ink=None)


def _groups(top, bottom):
    host = [_gl("u", 0, 544), _gl("=", 8, 544),
            _delim("parenleftbigg", 18, 558), _delim("parenrightbigg", 70, 558)]
    return [host, top, bottom]


def test_the_rows_of_a_matrix_join_its_host_row():
    groups = _groups([_gl("a", 30, 550), _gl("c", 55, 550)],
                     [_gl("d", 30, 538), _gl("e", 55, 538)])
    dm._absorb_delimited(groups, 10.0)
    assert len(groups[0]) == 8 and not groups[1] and not groups[2]


def test_one_row_alone_is_no_matrix():
    groups = _groups([_gl("a", 30, 550), _gl("c", 55, 550)], [])
    dm._absorb_delimited(groups, 10.0)
    assert groups[1]


def test_a_row_with_a_word_keeps_every_row_out():
    word = [_gl(c, 30 + 5 * i, 538) for i, c in enumerate("atan")]
    groups = _groups([_gl("a", 30, 550), _gl("c", 55, 550)], word)
    dm._absorb_delimited(groups, 10.0)
    assert groups[1] and groups[2]


def test_a_bar_between_the_pair_is_a_fraction_not_a_matrix():
    # sigma26-076 p45: `\Biggl(\frac{..}{..}\Biggr)`, its bar a rule
    groups = _groups([_gl("a", 30, 550), _gl("c", 55, 550)],
                     [_gl("d", 30, 538), _gl("e", 55, 538)])
    bar = SimpleNamespace(rect=(28.0, 546.0, 62.0, 546.0), role="fraction")
    dm._absorb_delimited(groups, 10.0, [bar])
    assert groups[1] and groups[2]


def test_a_bar_is_anchored_to_the_largest_glyph_under_it():
    # sigma26-076 p45: the row's first glyph was a script that later moved
    script = _gl("r", 0, 680, size=7.0)
    big = _gl("q", 30, 680, size=10.0)
    bar = SimpleNamespace(rect=(25.0, 672.5, 90.0, 672.5), role="fraction")
    assert dm._bar_anchor([script, big], bar) is big


def test_small_entries_set_close_are_still_columns():
    # held-out lib:75d36b26d9b3 p11: 6 pt entries 2.5 pt apart
    rows = [[_gl("1", 128.0, 568.8, 6.0, 3.6), _gl("0", 134.1, 568.8, 6.0, 3.6)],
            [_gl("0", 128.0, 563.2, 6.0, 3.6), _gl("1", 134.1, 563.2, 6.0, 3.6)]]
    assert len(structure._matrix_columns(rows, 6.0)) == 1


def test_a_body_holding_half_of_another_pair_is_no_matrix():
    row = _matrix_row()
    row.insert(4, g("parenrightBig", 10, 106, 40, family="math-extension",
                    text=")"))
    row[4] = row[4].__class__(**{**row[4].__dict__,
                                 "tex": row[4].tex.__class__(r"\right)", "delimiter",
                                                             None, "corpus")})
    tex = structure.to_tex(row)
    assert tex is None or r"\begin{array}" not in tex
