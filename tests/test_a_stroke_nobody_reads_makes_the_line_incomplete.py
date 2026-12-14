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
