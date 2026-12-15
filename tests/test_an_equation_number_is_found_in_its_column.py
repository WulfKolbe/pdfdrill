r"""
The number of an equation is known by its place: at the right margin of its column, apart from the formula. 2508.06988
p3 has two columns and the search for numbers knew only the right one, so `(2)` to `(5)` of the left stayed in their
formulas. 1205.5935 p71 sets its numbers in a list, 25 pt before the margin of the page.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

D = pytest.importorskip("pdfreader.docmodel_six")
from pdfreader import project_mmd as M
from pdfreader.texmap import TexToken


def _line(x, y, *parts, size=10.0):
    """parts: text, or a number: move on by so many points"""
    gs = []
    for part in parts:
        if not isinstance(part, str):
            x += part
            continue
        for c in part:
            if c != " ":
                gs.append(D.GlyphNode(id=f"{y}-{x}", page=1, rect=(x, y, x + 5, y + 7), text=c, cid=0, glyphname=c,
                                      fontname="CMR10", family="text", size=size, tex=TexToken(None, "unknown", None, "corpus"),
                                      matrix=(size, 0, 0, size, x, y), stream=len(gs)))
            x += 5
    return D.LineNode(id=f"l{y}-{x}", page=1, type="text", glyphs=gs, rect=(gs[0].rect[0], y, gs[-1].rect[2], y + 7))


def _page(lines, edge=None):
    p = D.PageNode(page=1, rect=(0, 0, 600, 800), lines=lines)
    p.column_edge = edge
    return p


def _number(page, line):
    return "".join(g.text for g in M.equation_number(line, *M.number_column(page, line)[::-1]))


def test_a_number_of_the_left_column_is_found():
    text = [_line(40, 700 - 12 * n, "wordswordswordswordswordswordswordswordswordswords") for n in range(6)]    # ends at 290
    text += [_line(310, 700 - 12 * n, "wordswordswordswordswordswordswordswordswordswords") for n in range(30)]
    eq = _line(100, 500, "f=g+h,", 145, "(2)")                                                                   # ends at 290
    page = _page(text + [eq], edge=305.0)
    assert _number(page, eq) == "(2)"


def test_an_argument_at_the_end_of_a_column_is_no_number():
    text = [_line(40, 700 - 12 * n, "wordswordswordswordswordswordswordswordswordswords") for n in range(6)]
    text += [_line(310, 700 - 12 * n, "wordswordswordswordswordswordswordswordswordswords") for n in range(30)]
    eq = _line(245, 500, "h+g=f(2)")                                                                             # ends at 285
    assert _number(_page(text + [eq], edge=305.0), eq) == ""


def test_numbers_that_end_at_one_place_have_a_margin_there():
    text = [_line(80, 700 - 12 * n, "wordsword" * 10) for n in range(8)]                                         # ends at 530
    eqs = [_line(200, 500 - 20 * n, "f=g+h,", 235, "(%d)" % n) for n in range(1, 4)]                             # ends at 480
    page = _page(text + eqs)
    assert [_number(page, e) for e in eqs] == ["(1)", "(2)", "(3)"]
    assert _number(_page(text + eqs[:1]), eqs[0]) == ""


def test_a_numbered_question_is_no_numbered_equation():
    text = [_line(40, 700 - 12 * n, "wordswordswordswordswordswordswordswordswordswords") for n in range(6)]
    text += [_line(310, 700 - 12 * n, "wordswordswordswordswordswordswordswordswordswords") for n in range(30)]
    item = _line(40, 500, "(3)", 5, "Does it generalize to varying numbers of any?")                         # 5 pt before the margin
    assert 290 - item.rect[2] == 5
    assert _number(_page(text + [item], edge=305.0), item) == ""


def test_a_row_of_numbers_names_relations_and_is_no_display():
    """sigma26-082 p23 sets the relation each step of a drawn proof uses over its `=` sign: `(6.2)  (6.5)  (6.2)`"""
    row = _line(100, 300, "(6.2)", 150, "(6.5)", 150, "(6.2)")
    assert M.equation_number(row, 520.0) == []
    one = _line(100, 300, "x = y", 380, "(6.2)")
    assert "".join(g.text for g in M.equation_number(one, 520.0)) == "(6.2)"
