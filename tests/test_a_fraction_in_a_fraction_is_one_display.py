r"""A fraction in a fraction's numerator or denominator is one display with it, and a drawn underscore in either
part stays inside that part (ldow2014_paper_03 p6's `\frac{\prod \frac{co-occurrence\_count..}{..}}{\sum\prod
\frac{..}{..}}` came out as three lines with the underscore after them)."""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfreader import docmodel_six as dm  # noqa: E402
from pdfreader import texmap as T  # noqa: E402


def _g(t, x, y, font="CMMI10"):
    fam = T.family_of(font)
    return dm.GlyphNode(id=f"{t}{x}{y}", page=1, rect=(x, y - 2, x + 5, y + 8), text=t, cid=ord(t), glyphname=t,
                        fontname="A+" + font, family=fam, size=10.0, tex=T.project(fam, t, ord(t), font),
                        matrix=(1, 0, 0, 1, x, y), stream=1, upright=True)


def _written(glyphs, rules):
    from pdfreader.structure import span_to_tex
    return (span_to_tex(dm.Span(id="s", kind="math", rect=(0, 0, 1, 1), glyphs=glyphs, rules=rules,
                                line_size=10.0)) or "").replace(" ", "")


def test_an_underscore_in_a_numerator_stays_in_it():
    bar = dm.RuleNode(id="r", page=1, rect=(10, 100, 32, 100), role="fraction")
    under = dm.RuleNode(id="u", page=1, rect=(16, 106, 19, 106), role="underscore")
    out = _written([_g("a", 10, 106), _g("b", 20, 106), _g("c", 18, 88)], [bar, under])
    assert out == r"\frac{a\_b}{c}"


def test_an_underscore_in_a_denominator_stays_in_it():
    bar = dm.RuleNode(id="r", page=1, rect=(10, 100, 32, 100), role="fraction")
    under = dm.RuleNode(id="u", page=1, rect=(16, 88, 19, 88), role="underscore")
    out = _written([_g("c", 18, 106), _g("a", 10, 88), _g("b", 20, 88)], [bar, under])
    assert out == r"\frac{c}{a\_b}"


def _rule(x0, y, x1):
    return NS(rect=(x0, y, x1, y))


def _ink(x0, base, x1, t="x"):
    return NS(rect=(x0, base - 2, x1, base + 7), baseline=base, text=t)


def _join(rules, anchors):
    groups = [[a] for a in anchors]
    dm._join_nested_fractions(groups, rules, {id(r): a for r, a in zip(rules, anchors)}, 9.0)
    return groups


def test_a_bar_inside_a_longer_bar_joins_its_row():
    outer, inner, other = _rule(75, 689, 266), _rule(144, 678, 265), _rule(75, 640, 266)
    a, b, c = _ink(60, 686, 70), _ink(150, 680, 160), _ink(80, 637, 90)
    assert _join([outer, inner, other], [a, b, c]) == [[a, b], [], [c]]


def test_a_bar_of_the_next_display_row_stays_apart():
    upper, lower = _rule(75, 689, 266), _rule(100, 660, 200)     # 3.2 em apart: the next row's fraction
    a, b = _ink(60, 686, 70), _ink(110, 657, 120)
    assert _join([upper, lower], [a, b]) == [[a], [b]]


def test_a_short_bar_under_a_long_one_stays_apart():
    outer, inner = _rule(272, 228, 376), _rule(304, 210, 319)   # 15 pt under 104: a script's fraction
    a, b = _ink(260, 225, 268), _ink(305, 212, 312)
    assert _join([outer, inner], [a, b]) == [[a], [b]]


def test_the_upper_fractions_denominator_between_the_bars_keeps_them_apart():
    upper, lower = _rule(100, 700, 200), _rule(120, 686, 180)   # two inline fractions on consecutive lines
    a, b = _ink(90, 697, 98), _ink(125, 688, 130)
    den = _ink(140, 693, 150, "6")                              # the upper fraction's denominator
    groups = [[a, den], [b]]
    dm._join_nested_fractions(groups, [upper, lower], {id(upper): a, id(lower): b}, 9.0)
    assert groups == [[a, den], [b]]
