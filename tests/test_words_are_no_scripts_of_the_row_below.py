r"""
Two printed rows came out as one, the smaller one as its superscripts. a conference paper, p1: the `inf` of the address
`{..}@mpi-inf.mpg.de` was read as the operator, and the affiliations centred over it became its limit. lib:7966efca2130
p2: a footer row in 7.9 pt lost its first word to the page number printed before it. 2507.05835 p22 and 2001.08893 p6:
an underline, a table's rules and a fraction at the start of a line each joined two lines of words.
"""
import sys
from types import SimpleNamespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

D = pytest.importorskip("pdfreader.docmodel_six")
from pdfreader.texmap import TexToken


def _row(text, x=100.0, y=100.0, size=10.0):
    out = []
    for n, c in enumerate(text):
        if c != " ":
            out.append(D.GlyphNode(id=f"{y}-{n}", page=1, rect=(x, y - 0.2 * size, x + 0.5 * size, y + 0.7 * size), text=c,
                                   cid=0, glyphname="hyphen" if c == "-" else c, fontname="X+NimbusSanL-Regu", family="text",
                                   size=size, tex=TexToken(None, "unknown", None, "corpus"),
                                   matrix=(size, 0, 0, size, x, y), stream=n))
        x += 0.5 * size
    return out


def _names(text):
    return [g.text for g in D._merge_operator_names(_row(text)) if g.tex.kind == "bigop"]


def test_a_name_after_a_text_hyphen_is_part_of_a_word():
    assert _names("mpi-inf.mpg") == []
    assert _names("x inf y") == [r"\inf"]


def test_a_sentence_in_small_type_keeps_its_words():
    row = _row("Alle Rechte sind vorbehalten", size=7.0)
    assert len(D._word_glyphs(row, 10.0)) == len(row)


def test_a_few_small_words_may_still_be_a_script():
    """`(-1)^{even}`, a limit `causal, triangulated`"""
    assert D._word_glyphs(_row("even", size=7.0), 10.0) == set()
    assert D._word_glyphs(_row("causal triangulated", size=7.0), 10.0) == set()


def _bar(x0, x1, y):
    return SimpleNamespace(rect=(x0, y, x1, y + 0.4), role="fraction")


def test_a_line_over_the_middle_of_words_is_no_fraction_bar():
    below = _row("a self similar", x=100.0, y=90.0)            # `self` from 110 to 130
    assert D._is_an_underline(_bar(115.0, 125.0, 101.0), [], below)
    assert D._is_an_underline(_bar(115.0, 150.0, 101.0), [], below)
    assert not D._is_an_underline(_bar(109.0, 131.0, 101.0), [], below)    # the whole word may be a denominator


def test_a_line_under_a_word_of_a_sentence_is_no_fraction_bar():
    above, below = _row("very sad and", x=100.0, y=102.0), _row("feel better but", x=100.0, y=90.0)
    assert D._is_an_underline(_bar(125.0, 140.0, 101.0), above, below)         # `sad`
    assert not D._is_an_underline(_bar(99.0, 161.0, 101.0), above, below)      # all of them are the numerator


def test_a_line_under_an_index_in_a_sentence_is_no_fraction_bar():
    above = _row("map d", x=100.0, y=103.0) + _row("c", x=125.0, y=101.5, size=7.0)
    below = _row("suchthat lies", x=100.0, y=91.0)
    assert D._is_an_underline(_bar(125.0, 128.0, 100.5), above, below)
    small = _row("b", x=125.0, y=94.6, size=7.0)         # both parts in one size: a fraction in the text
    assert not D._is_an_underline(_bar(125.0, 128.5, 100.5), _row("c", x=125.0, y=101.7, size=7.0), small)


def test_a_line_close_over_a_letter_of_a_sentence_is_an_overline():
    below = _row("the conjugate q lies", x=100.0, y=95.0)
    assert D._is_an_underline(_bar(170.0, 175.0, 100.7), _row("p", x=170.0, y=106.0), below)


def test_a_script_in_a_denominator_of_names_makes_no_overline():
    """1706.10192 p4: the denominator's own line is 8.5 pt under the bar, its raised `+` only 5.9"""
    below = _row("exp rel q d exp rel", x=100.0, y=91.5, size=9.0) + _row("+", x=186.0, y=94.1, size=7.3)
    assert not D._is_an_underline(_bar(100.0, 190.0, 100.0), _row("exp rel q d", x=120.0, y=103.9, size=9.0), below)


def test_a_sum_or_a_root_under_the_bar_makes_no_overline():
    """2104.03466 p5's `Softmax(\\frac{QK^T}{\\sqrt{d_k}})`: the root hangs from its top edge, close under the bar"""
    root = _row("R", x=176.0, y=96.5)[0]
    root.text, root.glyphname = "\u221a", "radical"
    below = _row("Attention Softmax d", x=90.0, y=91.5) + [root]
    assert not D._is_an_underline(_bar(174.0, 190.0, 100.0), _row("QKT", x=175.0, y=104.0), below)


def test_an_underlined_word_is_told_from_an_overlined_letter():
    """a word keeps its line only when its rule is no fraction bar any more: 1705.02522 p3's `If` went to the line above"""
    above, below = _row("lips also If you take", x=100.0, y=101.4), _row("would probably develop", x=100.0, y=90.0)
    assert D._is_an_underline(_bar(150.0, 160.0, 100.0), above, below) == "words"
    below = _row("the conjugate q lies", x=100.0, y=95.0)
    assert D._is_an_underline(_bar(170.0, 175.0, 100.7), _row("p", x=170.0, y=106.0), below) == "overline"


def test_a_line_of_text_under_a_word_is_no_limit():
    name = _row("Senior", x=200.0, y=100.0)
    assert D._limit_under(name, name + _row("in A", x=208.4, y=92.0, size=6.6))
    assert not D._limit_under(name, name + _row("the departments of electrical engineering and others", x=129.0, y=92.0, size=6.6))


def test_rules_that_meet_end_to_end_rule_cells():
    a, b = _bar(100.0, 160.0, 90.0), _bar(160.0, 240.0, 90.0)
    assert D._is_grid_rule(a, [a, b]) and D._is_grid_rule(b, [a, b])
    c = _bar(162.4, 240.0, 90.0)                              # two fractions side by side
    assert not D._is_grid_rule(a, [a, c])


def test_two_lines_with_the_same_ends_around_one_row_rule_a_table():
    up, dn = _row("same  different", x=120.0, y=112.0), _row("196  7587", x=125.0, y=100.0)
    a, b = _bar(100.0, 220.0, 109.0), _bar(100.0, 220.0, 97.0)
    assert D._between_table_rows(a, up, dn, [a, b], [])
    inner = _bar(101.2, 218.8, 97.0)                           # a fraction in a fraction
    assert not D._between_table_rows(a, up, dn, [a, inner], [])


def test_a_fraction_at_the_start_of_a_line_has_its_line():
    row = _row("log L", x=100.0, y=107.0) + _row("log H", x=100.0, y=93.0)
    bar = _bar(100.0, 125.0, 102.5)
    assert not D._is_its_own_host(row, bar, 10.0)
    assert D._is_its_own_host(row + _row("+ N", x=128.0, y=100.0), bar, 10.0)
    # 1903.04829 p13: the line holds only the limits of the fraction's sums, the sums stand in another row
    assert not D._is_its_own_host(row + _row("+ N", x=128.0, y=100.0), bar, 10.0, _row("m", x=110.0, y=107.0))


def test_a_denominator_grouped_with_the_row_over_the_bar_makes_a_fraction():
    """2103.01507 p172: a fraction in an index; the next line of words is 18 pt lower, the bar's ends fall into a word there"""
    above = _row("F", x=100.0, y=102.8) + _row("XZ", x=110.0, y=102.0, size=5.0) + _row("N", x=111.5, y=96.0, size=5.0)
    below = _row("a combination of words", x=100.0, y=82.0)
    assert not D._is_an_underline(_bar(110.0, 115.0, 100.0), above, below)
    assert not D._is_an_underline(_bar(112.0, 127.0, 100.0), [], below)             # too far above the words
    # 2605.12061 p24: the numerator grouped with the row under the bar
    parts = _row("B", x=100.0, y=104.4) + _row("gate", x=105.0, y=93.8, size=7.0) + _row("gate", x=145.0, y=93.8, size=7.0)
    assert not D._is_an_underline(_bar(100.0, 120.0, 100.0), _row("gate", x=105.0, y=109.2, size=7.0), parts)


def test_the_partition_lines_of_a_matrix_stay_with_it():
    """1511.08771 p102: two lines with the same ends, between two tall parentheses"""
    upper, middle = _row("1 O", x=130.0, y=114.0), _row("abc def ghi", x=110.0, y=100.0)
    bars = [_bar(100.0, 200.0, 110.0), _bar(100.0, 200.0, 96.0)]
    tall = _row("(", x=94.0, y=100.0) + _row(")", x=201.0, y=100.0)
    assert D._between_table_rows(bars[0], upper, middle, bars, [])
    tall[0].text, tall[1].text = "\uf8ed", "\uf8f8"
    assert not D._between_table_rows(bars[0], upper, middle, bars, tall)


def test_a_figure_legend_is_a_word_at_any_size():
    """lib:5eaca668d00e p12: a 6.1 pt legend `ADAPT-Clifford` 12.4 pt under its panel title was taken in as scripts"""
    row = _row("ADAPT Clifford", size=6.1)
    assert D._word_glyphs(row, 10.0) == set()
    assert len(D._word_glyphs(row, 10.0, any_size=True)) == len(row)


def test_each_glyph_knows_its_word_so_a_word_moves_whole():
    """arxiv.1910.06048 p2: a 2.8 pt label kept `imilarit` while its `S` and `y` moved"""
    row = _row("Cosine Similarity", size=2.84)
    word_of = {}
    D._word_glyphs(row, 10.0, any_size=True, runs_out=word_of)
    assert len(word_of) == len(row) and len(set(word_of.values())) == 2
    assert word_of[id(row[6])] == word_of[id(row[-1])] != word_of[id(row[0])]
