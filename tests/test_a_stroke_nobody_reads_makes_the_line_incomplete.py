r"""`n^{\underline{k}}` came out as `n^{k}` in a line that counted as complete (arxiv 1903.04829 p13).

The underline of a letter alone on its row had no role, the line did not take the stroke, and nothing said so.
"""
from types import SimpleNamespace as N

from pdfreader import docmodel_six as dm


def _g(text, x0, x1, base, size, math=True):
    return N(text=text, rect=(x0, base - 2, x1, base + size * 0.7), baseline=base, size=size, is_math=math,
             glyphname=text, family="math-italic", tex=None, stream=-1)


def _rule(x0, x1, y, role="unknown"):
    return dm.RuleNode(id="r", page=0, rect=(x0, y, x1, y), role=role)


N_K = [_g("n", 330.8, 336.8, 509.1, 10), _g("k", 336.8, 341.0, 514.2, 7), _g("(", 341.5, 345.4, 509.1, 10)]


def test_a_script_alone_on_its_row_is_underlined():
    assert dm._rule_role(_rule(337.65, 340.24, 513.0), N_K, 10.0) == "underline"


def test_a_full_size_word_alone_over_a_short_rule_is_not():
    """a table entry over its rule"""
    assert dm._rule_role(_rule(337.0, 347.0, 511.5), [_g("k", 337.0, 347.0, 514.2, 10)], 10.0) != "underline"


def test_the_stroke_goes_to_the_row_that_holds_its_letter():
    rows = [[_g("C", 227, 235, 504, 10)], N_K, [_g("k", 337, 341, 498, 7)]]
    assert dm._underlined_by(_rule(337.65, 340.24, 513.0), rows) == 1
    assert dm._underlined_by(_rule(400, 405, 513.0), rows) is None


def _line(glyphs, rules=()):
    return dm.LineNode(id="p0l0", page=0, rect=(330, 500, 350, 520), type="formula", glyphs=glyphs, rules=list(rules))


def test_a_stroke_in_the_maths_that_no_line_took_is_noted():
    r = _rule(337.65, 340.24, 513.0)
    ln = _line(N_K)
    dm._note_loose_strokes([ln], [r])
    assert ln.loose == [r]


def test_a_stroke_that_was_taken_or_lies_outside_is_not():
    r, far = _rule(337.65, 340.24, 513.0), _rule(337.65, 340.24, 560.0)
    ln = _line(N_K, [r])
    dm._note_loose_strokes([ln], [r, far])
    assert ln.loose == []


def _run(text, x0, base, size=10.0, w=5.0, math=True):
    return [_g(c, x0 + i * w, x0 + (i + 1) * w, base, size, math) for i, c in enumerate(text)]


def test_a_bar_as_wide_as_the_maths_under_it_is_its_overline():
    r"""`\overline{\Sigma(p_1, p_2, p_3)}` (a board page) was a separator: 5 em wide, text above"""
    text = _run("thespheresandtheequationabove", 60, 512, math=False)
    assert dm._rule_role(_rule(100, 150, 509.7), _run("S(p1,p2,p)", 100, 500) + text, 10.0) == "overline"


def test_a_denominator_as_wide_as_its_bar_stays_one():
    top = _run("a+b", 117.5, 514)
    assert dm._rule_role(_rule(100, 150, 509.7), _run("S(p1,p2,p)", 100, 500) + top, 10.0) == "fraction"


def test_the_row_of_a_table_under_its_rule_is_not_overlined():
    row = _run("ab", 100, 500) + _run("cd", 140, 500)
    assert not dm._overlines_maths(_rule(100, 150, 509.7), row, 10.0)


def test_the_box_of_a_slanted_last_letter_may_fall_short():
    """`R^*df`, 1.3 pt at 12 pt (2009.10417 p6)"""
    run = _run("Rdf", 324.0, 483.9, 12.0, 8.0)
    assert dm._overlines_a_run(_rule(324.0, 349.3, 493.7), run, 12.0)
    assert not dm._overlines_a_run(_rule(324.0, 353.0, 493.7), run, 12.0)


def test_the_line_above_an_inline_fraction_does_not_hide_its_numerator():
    r"""`\frac{F}{s^k}` (1604.04795 p4) with `s` of the text line above within reach"""
    glyphs = [_g("F", 272.3, 277.4, 458.5, 7), _g("s", 271.3, 275.1, 451.0, 7), _g("k", 275.1, 278.9, 453.0, 5),
              _g("s", 269.5, 274.2, 465.5, 10)]
    assert not dm._overlines_maths(_rule(271.3, 279.5, 457.0), glyphs, 10.0)


def test_a_numerator_that_ends_in_a_script_is_one():
    r"""`\frac{m+\gamma^u}{m+E\gamma^u}` (1705.02519 p6): without its `u` the numerator stands off centre"""
    top = _run("m+g", 102, 513.3, 7.0, 12.0) + [_g("u", 138, 148, 516.3, 5)]
    assert not dm._overlines_maths(_rule(100, 150, 510.0), _run("m+Eg^u", 100, 500.5, 7.0, 50 / 6) + top, 10.0)


def test_a_numerator_off_centre_is_one():
    r"""Chats-5 p6, set in Word: `\\frac{1}{q^{k-1}}` with the 1 off the bar's centre"""
    glyphs = _run("qk-1", 100, 500.5, 10.0, 6.25) + [_g("1", 107, 112, 514, 10)]
    assert not dm._overlines_maths(_rule(100, 125, 510.0), glyphs, 10.0)
