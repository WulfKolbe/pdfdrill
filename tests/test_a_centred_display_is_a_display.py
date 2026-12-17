"""
Centred displays the classifier typed as prose (eqlists T1, author LaTeX).

- A `leqno` number, its display centred in the room the number leaves
  (2103.01507 p114 (5.7.20): 4.8 pt after the number, 5.1 pt before the
  margin), is an equation number with less than three ems after it.
- A display in the LEFT column of a two-column page is centred in that
  column, not in the page's margins (1510.06699 p12 (43): page margins
  317-562, its column 54-297).
- A word set as a script (`f_{\\mathrm{pro\\acute{e}t}\\ast}`, 1205.3463 p52)
  or set off by quads (`\\quad where \\quad`, 1205.5935 p57) is not prose;
  the same words in a sentence still are.

The lines are the pages' own, frozen.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import docmodel_six as dm
from pdfreader import project_mmd as mmd
from pdfreader.texmap import TexToken

FIX = Path(__file__).parent / "fixtures" / "centred_displays.lines.json"


def _tup(v):
    return tuple(v) if isinstance(v, list) else v


def _line(name):
    d = json.loads(FIX.read_text())[name]
    glyphs = []
    for g in d["glyphs"]:
        g = {k: _tup(v) for k, v in g.items()}
        g["tex"] = TexToken(*g["tex"]) if g["tex"] is not None else None
        glyphs.append(dm.GlyphNode(**g))
    rules = [dm.RuleNode(**{k: _tup(v) for k, v in r.items()}) for r in d["rules"]]
    ln = dm.LineNode(id=d["id"], page=d["page"], rect=tuple(d["rect"]),
                     type=d["type"], glyphs=glyphs, rules=rules)
    return ln, d["_bounds"]


def test_a_left_number_with_the_display_centred_after_it():
    ln, (left, right) = _line("leqno")
    tag = mmd.equation_number(ln, right, left)
    assert "".join(g.text for g in tag) == "(5.7.20)"
    assert mmd.is_display(ln, left, right)


def test_a_display_centred_in_its_own_column():
    ln, (left, right) = _line("column")
    assert not mmd.is_display(ln, left, right)            # the page's margins
    assert mmd.is_display(ln, 54.0, 297.07472, centred_only=True)


def test_a_wide_display_is_centred_in_what_the_number_at_its_right_leaves():
    """1510.06699 p12 (42): 6.3 pt from the column's edge, 6.0 pt to the number, 24 pt to the edge behind it."""
    ln, _ = _line("right")
    tag = mmd.equation_number(ln, 297.07472, 54.0)
    assert "".join(g.text for g in tag) == "(42)"
    assert mmd.is_display(ln, 54.0, 297.07472, centred_only=True)


def test_a_number_close_to_a_display_centred_before_it():
    """1510.06699 p37 (217): 5.0 pt after the display, as far as the display from the column's edge."""
    ln, (left, right) = _line("right_tight")
    tag = mmd.equation_number(ln, right, left)
    assert "".join(g.text for g in tag) == "(217)"
    assert mmd.is_display(ln, left, right, centred_only=True)
    # the same gap in a line flush with its column is not a number's
    assert mmd.equation_number(ln, right, left + 5.0) == []


def test_the_first_row_of_a_broken_display_with_its_number_at_the_left():
    """2103.01507 p115 (5.7.26) is not centred, and its number stands close; p259's
    sentence "(11.3.27) because the additional .." opens the same way."""
    ln, (left, right) = _line("leqno_first_row")
    assert "".join(g.text for g in mmd.equation_number(ln, right, left)) == "(5.7.26)"
    assert mmd.is_display(ln, left, right)
    ln, (left, right) = _line("leqno_prose")
    assert mmd.equation_number(ln, right, left) == []
    assert not mmd.is_display(ln, left, right)


def test_a_word_set_as_a_script_is_not_prose():
    ln, (left, right) = _line("script")
    assert mmd.is_display(ln, left, right)
    ln, (left, right) = _line("script_prose")
    assert not mmd.is_display(ln, ln.rect[0] - 50.0, right)


def test_a_word_between_quads_is_not_prose():
    ln, (left, right) = _line("quad")
    assert mmd.is_display(ln, left, right)
    ln, (left, right) = _line("quad_prose")
    assert not mmd.is_display(ln, ln.rect[0] - 50.0, right)


def test_an_operator_name_with_its_argument_is_no_word():
    """lib:a5bfafbb1e44 p8's numbered (16) `\\phi = arccosx`: the argument set
    tight against `arccos` made a seven-letter "word" and the display prose."""
    ln, (left, right) = _line("opname")
    assert mmd.is_display(ln, left, right)
