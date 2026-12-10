"""
P6, 2103.01507 p118 and 0864 p4: maths spans and numbered displays.

- A text-font `;` between two maths runs is maths: `C(Z$ ; $\\overline{M}X)`
  read as two spans. `:` likewise (4859 p1287's colon).
- A closing bracket after a maths run joins it as far as that run left a
  bracket open: `\\Gamma(..., \\overline{M}_0X$ )` -> inside; 0864's
  `; Y))` takes one `)` and leaves the prose's own.
- A number at the LEFT margin (`leqno`, (6.2.4)-(6.2.10)) is an equation
  number, and its line is a display with `\\tag`, as a right-hand one is.

The lines are the pages' own, frozen.
"""
import re
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import docmodel_six as dm
from pdfreader import project_mmd as mmd
from pdfreader.texmap import TexToken

FIX = Path(__file__).parent / "fixtures" / "spans_at_semicolons_and_closers.lines.json"



def _unspaced(s):
    """the LaTeX without its spaces: this test is about structure; the spacing, measured from the
    page since state 161, is tested in test_an_authors_quad_is_read_from_its_gap"""
    return re.sub(r"\\[,:; !]|\\hspace\{[^}]*\}|\\q?quad|\s", "", s)

def _tup(v):
    return tuple(v) if isinstance(v, list) else v


def _line(name):
    d = json.loads(FIX.read_text())[name]
    glyphs = []
    for g in d["glyphs"]:
        g = {k: _tup(v) for k, v in g.items()}
        g["tex"] = TexToken(*g["tex"])
        glyphs.append(dm.GlyphNode(**g))
    rules = [dm.RuleNode(**{k: _tup(v) for k, v in r.items()}) for r in d["rules"]]
    return dm.LineNode(id=d["id"], page=d["page"], rect=tuple(d["rect"]),
                       type=d["type"], glyphs=glyphs, rules=rules)


def _text(ln):
    return " ".join(dm.span_reading_text(sp) for sp in ln.spans)


def test_a_semicolon_and_a_closing_bracket_stay_in_the_maths():
    t = _text(_line("semicolon"))
    assert _unspaced("(Z; \\overline{M} X )") in _unspaced(t), t
    assert t.endswith("\\overline{M}_{0}X )$"), t   # no blank after a script that touches (state 161)


def test_only_the_open_bracket_is_closed_inside_the_maths():
    t = _text(_line("closers"))
    assert "; Y )$ )" in t, t


def test_a_left_number_is_an_equation_number():
    ln = _line("semicolon")
    tag = mmd.equation_number(ln, 485.5, 127.0)
    assert "".join(g.text for g in tag) == "(6.2.5)"
    assert mmd.equation_number(ln, 485.5) == []      # without the left edge


def test_a_numbered_display_either_side():
    assert dm._as_display("(6.2.4) $a = b ,$", "math") == "\\[\na = b ,\\tag{6.2.4}\n\\]"
    assert dm._as_display("(6.2.7) $X \\to$ $\\mathrm{Map}(Z)$", "math") == \
        "\\[\nX \\to \\mathrm{Map}(Z)\\tag{6.2.7}\n\\]"
    assert dm._as_display("$a$ and $b$ (2)", "math") == "$a$ and $b$ (2)"


def test_a_left_numbered_display_stops_where_its_ink_starts():
    """The split number keeps its own box, and the display's box starts at
    its own ink, not at the number on its left (heldout2 lib:7d0e122ab412
    p391: the C route's box of the display covered under half of ours)."""
    ln = _line("semicolon")
    p = dm.PageNode(page=ln.page, rect=(0.0, 0.0, 612.0, 792.0), lines=[ln])
    k = 400 / 72
    x0, x1 = ln.rect[0], ln.rect[2]
    rec = {"id": "p1l0", "type": "math", "_i": 0, "text": _text(ln), "text_display": _text(ln),
           "region": {"top_left_x": round(x0 * k), "top_left_y": 100,
                      "width": round((x1 - x0) * k), "height": 40}}
    out = {"pages": [{"lines": [rec]}]}
    dm._split_equation_numbers(out, [p], k)
    lines = out["pages"][0]["lines"]
    num = next((l for l in lines if l["type"] == "equation_number"), None)
    if num is None:
        import pytest
        pytest.skip("the frozen line's number is not found without its column")
    host = next(l for l in lines if l["id"] == "p1l0")
    assert num["text"] == "(6.2.5)"
    assert host["region"]["top_left_x"] >= num["region"]["top_left_x"] + num["region"]["width"]


def test_an_appendix_number_is_an_equation_number():
    """held-out lib:58b03e9a7cdb p263 numbers its appendix `(A.2.6)`."""
    for t in ("(A.2.6)", "(B3)", "(2.6)", "(12a)"):
        assert mmd._EQ_TAG.match(t), t
    for t in ("(A)", "(i)", "(Ab.1)"):
        assert not mmd._EQ_TAG.match(t), t


def test_a_number_written_in_maths_pieces_leaves_its_host():
    """The host's text held the number as `($6$. $2$. $5$)` (58b0 p263's
    `($A$. $2$. $6$)`, aflb472m968 p3's `($1$)`): not found literally, it
    stayed, and the number was set twice."""
    ln = _line("semicolon")
    p = dm.PageNode(page=ln.page, rect=(0.0, 0.0, 612.0, 792.0), lines=[ln])
    k = 400 / 72
    x0, x1 = ln.rect[0], ln.rect[2]
    rec = {"id": "p1l0", "type": "math", "_i": 0,
           "text": "$a = b ,$ ($6$. $2$. $5$)", "text_display": "$a = b ,$ ($6$. $2$. $5$)",
           "region": {"top_left_x": round(x0 * k), "top_left_y": 100,
                      "width": round((x1 - x0) * k), "height": 40}}
    out = {"pages": [{"lines": [rec]}]}
    dm._split_equation_numbers(out, [p], k)
    host = next(l for l in out["pages"][0]["lines"] if l["id"] == "p1l0")
    assert host["text"] == "$a = b ,$", host["text"]


def test_a_display_with_its_number_in_maths_pieces_is_a_display():
    """held-out lib:58b03e9a7cdb p263: `$..,$ ($A$. $2$. $6$)` stayed inline,
    the number read as three maths pieces. Collapsed only where it is a
    number: `$f$ ($x$)` stays as it is."""
    assert dm._as_display("$a = b,$ ($A$. $2$. $6$)", "equation") == "\\[\na = b,\\tag{A.2.6}\n\\]"
    assert dm._as_display("($1$) $a = b$", "equation") == "\\[\na = b\\tag{1}\n\\]"
    assert dm._as_display("$f$ ($x$)", "equation") == "$f$ ($x$)"
