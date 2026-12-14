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


def test_a_stroke_that_was_read_or_lies_outside_is_not():
    r, far = _rule(337.65, 340.24, 513.0, "underline"), _rule(337.65, 340.24, 560.0)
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


def test_a_stroke_the_line_took_and_nobody_read_is_noted():
    r"""the shaft of `\xrightarrow{A}` (2109.03377 p19): taken by its line, role unknown"""
    r = _rule(331.0, 339.0, 512.0)
    ln = _line(N_K, [r])
    dm._note_loose_strokes([ln], [r])
    assert ln.loose == [r]


def test_a_bar_with_the_role_of_an_underscore_under_a_letter_is_noted():
    r"""`\|\underline{t}\|` (2507.05835 p22) was read `\|\_t\|`; an underscore has no ink in its own width"""
    under, char = _rule(331.0, 336.0, 507.0, "underscore"), _rule(346.0, 350.0, 507.0, "underscore")
    ln = _line(N_K, [under, char])
    dm._note_loose_strokes([ln], [under, char])
    assert ln.loose == [under]


def _rows(*baselines):
    return [dm.LineNode(id=f"p0l{i}", page=0, rect=(100, b - 2, 140, b + 7), type="formula",
                        glyphs=_run("a+bcdefg", 100, b), rules=[]) for i, b in enumerate(baselines)]


def test_the_rows_a_display_fell_into_at_its_bars_are_incomplete():
    r"""`< \frac{(1+e)np}{2} + \ldots` (2211.06540 p11): the row of the numerators counted as complete"""
    up, down, far = rows = _rows(514.0, 500.0, 480.0)
    r = _rule(100, 140, 509.5)
    dm._note_loose_strokes(rows, [r])
    assert (up.loose, down.loose, far.loose) == ([r], [r], [])


def test_the_line_above_an_unread_overline_is_not_its_numerator():
    r"""`\overline{D}` (2304.03150 p8) under a line of text with maths, 1.02 em above the bar"""
    up, down = rows = _rows(519.7, 500.0)
    dm._note_loose_strokes(rows, [_rule(100, 140, 509.5)])
    assert up.loose == down.loose == []


def test_the_rules_of_a_table_a_footnote_and_a_link_are_no_part_of_a_formula():
    cells = [dm.LineNode(id=f"p0l{i}", page=0, rect=(100, b - 2, 300, b + 7), type="formula",
                         glyphs=_run("a", 100, b) + _run("b", 200, b) + _run("c", 295, b), rules=[])
             for i, b in enumerate((514.0, 500.0))]
    dm._note_loose_strokes(cells, [_rule(98, 302, 509.5, "separator")])
    foot = _rows(514.0) + [dm.LineNode(id="p0l9", page=0, rect=(100, 498, 400, 507), type="formula",
                                       glyphs=_run("x" * 60, 100, 500.0), rules=[])]
    dm._note_loose_strokes(foot, [_rule(100, 140, 509.5, "separator")])
    link = _rule(331.0, 345.0, 507.0, "separator")
    ln = _line([_g("<", 331, 335, 509, 10)] + _run("hal", 335, 509, w=3.3, math=False), [link])
    dm._note_loose_strokes([ln], [link])
    assert [x.loose for x in cells + foot + [ln]] == [[]] * 5


def test_a_numerator_alone_is_enough_when_a_formula_took_the_bar():
    r"""2211.06540 p11: the denominators `2 2` of two bars are a line of text"""
    r = _rule(100, 140, 509.5)
    up = _rows(514.0)[0]
    up.glyphs += _run("c+defghi", 190, 514.0)
    up.rect = (100, 512, 230, 521)
    main = dm.LineNode(id="p0l5", page=0, rect=(90, 505, 240, 514), type="formula", rules=[r],
                       glyphs=_run("<", 90, 507) + _run("+xy", 150, 507))
    dm._note_loose_strokes([up, main], [r])
    assert (up.loose, main.loose) == ([r], [r])


def test_the_edge_of_a_frame_is_no_stroke_of_the_formula():
    """`F = E + BI` in a box (1411.5002 p52) is read right"""
    edge, side = _rule(329.0, 347.0, 505.0, "separator"), dm.RuleNode(id="s", page=0, rect=(329, 505, 329, 520), role="unknown")
    ln = _line(N_K, [edge])
    dm._note_loose_strokes([ln], [edge, side])
    assert ln.loose == []


def test_the_shaft_of_an_arrow_is_no_underscore():
    r"""`] \xrightarrow{\simeq} f` (2503.11719 p17) was read `]\_f`: the stroke stands 0.25 em over the baseline"""
    shaft, char = _rule(346.0, 356.0, 511.6, "underscore"), _rule(346.0, 350.0, 508.6, "underscore")
    for r, want in ((shaft, [shaft]), (char, [])):
        ln = _line(N_K + [_g("f", 357, 362, 509.1, 10)], [r])
        dm._note_loose_strokes([ln], [r])
        assert ln.loose == want


def test_a_root_sign_at_the_height_of_the_numerator_is_no_line_of_text():
    r"""`\frac{(1+e)p}{2} + 6\sqrt{e}` (2211.06540 p11 (21)): the sign hangs from its top, 0.1 em over the numerator"""
    glyphs = _run("(1+e)p", 100, 514.7, 10.9, 6.3) + [_g("2", 116, 121.5, 499.8, 10.9), _g("√", 158, 167, 515.7, 10.9)]
    assert dm._rule_role(_rule(100, 137.8, 510.0), glyphs, 10.9) == "fraction"
    text = glyphs[:-1] + [_g("x", 158, 167, 514.7, 10.9)]
    assert dm._rule_role(_rule(100, 137.8, 510.0), text, 10.9) != "fraction"
