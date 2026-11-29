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
    assert r"\begin{matrix}a^{b}&c\\d&e\end{matrix}" in flat, tex


def test_two_matrices_on_a_row_keep_the_row_baseline():
    row = _matrix_row()
    more = [g("equal", 10, 100, 72, family="math-symbol", text="="),
            g("parenleftbigg", 10, 114, 82, family="math-extension", text="("),
            g("x", 10, 106, 90), g("y", 10, 94, 90), g("z", 10, 94, 96),
            g("parenrightbigg", 10, 114, 104, family="math-extension",
              text=")")]
    tex = structure.to_tex(row + more)
    assert tex is not None and tex.count(r"\begin{matrix}") == 2, tex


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
    assert tex is None or r"\begin{matrix}" not in tex


def test_a_line_holding_a_matrix_is_kept_whole():
    # Uebung_02 p1: upright digits are text by font, and x-order cut the
    # matrix line into `$A := \Biggl(1$ 02 $1\Biggr)`
    host = [_gl("A", 0, 544), _gl("=", 8, 544),
            _delim("parenleftbigg", 18, 558), _delim("parenrightbigg", 70, 558)]
    rows = [_gl("1", 30, 550), _gl("0", 55, 550), _gl("2", 30, 538), _gl("1", 55, 538)]
    assert dm._holds_a_matrix(host + rows)
    assert not dm._holds_a_matrix(host + rows[:2])


def test_a_whole_line_keeps_its_equation_number_out_of_the_maths():
    # gate page 5a5c p4: kept in the maths span, `(2)` lost its brackets to
    # the text-face peel and read `$...$ ($2$)`; the display came out inline
    def t(text, x0, math=False):
        sg = _gl(text, x0, 500)
        sg.is_math = math
        return sg
    body = [t("x", 0, True), t("=", 8, True), t("1", 16)]
    num = [t("(", 120), t("2", 126), t(")", 132)]
    assert dm._number_tail(body + num) == 3
    # no gap of two em: the bracket belongs to the formula
    near = [t("(", 24), t("2", 30), t(")", 36)]
    assert dm._number_tail(body + near) == 6
    # a bracket in a maths font is the formula's own
    assert dm._number_tail(body + [t("(", 120, True), t("2", 126), t(")", 132)]) == 6
    # not a number
    assert dm._number_tail(body + [t("(", 120), t("a", 126), t("b", 131), t(")", 137)]) == 7


def test_a_large_operator_inside_a_pair_is_no_matrix_row():
    # sigma26-090 p28: `\biggl( \sum_{x \in D_n} F(x) \biggr)` -- the sum
    # sits on a baseline of its own, and it is no entry
    host = [_gl("q", 0, 544),
            _delim("parenleftbigg", 18, 558), _delim("parenrightbigg", 70, 558)]
    inner = [_gl("∑", 26, 538), _gl("F", 40, 544), _gl("x", 50, 544)]
    assert not dm._holds_a_matrix(host + inner)


def test_a_matrix_row_beside_a_numerator_is_no_text_line():
    # Uebung12 p2: A^{-1} = \frac{1}{\det A} \biggl( d & -b \\ -c & a \biggr).
    # The matrix's top row sits within 0.1 em of the numerator's baseline; it
    # is the pair's content, not a line running across the bar.
    bar = SimpleNamespace(rect=(146.4, 601.2, 169.4, 601.2), role="unknown")
    num = [_gl("1", 155.5, 605.5)]
    den = [_gl("d", 147.0, 591.9), _gl("A", 162.0, 591.9)]
    pair = [_delim("parenleftbigg", 172.0, 610.0), _delim("parenrightbigg", 215.0, 610.0)]
    pair[0].rect = (172.0, 585.0, 178.0, 622.0); pair[1].rect = (215.0, 585.0, 221.0, 622.0)
    entries = [_gl("d", 182.0, 604.8), _gl("b", 200.0, 604.8),
               _gl("c", 182.0, 592.8), _gl("a", 200.0, 592.8)]
    glyphs = num + den + pair + entries
    for g in glyphs:
        delim = g.tex.kind == "delimiter"
        g.family = "math-extension" if delim else "math-italic"
        g.is_math = True
        g.upright = True
        g.fontname = "CMEX10" if delim else "CMMI10"
    assert dm._rule_role(bar, glyphs, 10.0, [bar]) == "fraction"
