r"""An underscore the page draws as a rule between two letters of prose is kept, `image\_footnote`.

LaTeX's `\_` in OT1 is a rule, not a glyph. A maths span writes its rules; a text span has none, so the
character was lost and the two halves printed as two words: 2509.22186 p14's table cell `image_footnote` read
`image footnote`. The line had even called this rule an `overline` (no letter stands under it), so the test is
the rule's place: on the baseline of the letters it joins, between them, under none.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

texmap = pytest.importorskip("pdfreader.texmap")
dm = pytest.importorskip("pdfreader.docmodel_six")

# 2509.22186 p14, the cell `image_footnote`: URW Palladio at 7.97 pt on baseline 633.6
_X = [("i", 216.9, 219.2), ("m", 219.2, 226.2), ("a", 226.2, 230.2), ("g", 230.2, 234.7), ("e", 234.7, 238.5),
      ("f", 241.4, 244.0), ("o", 244.0, 248.4), ("o", 248.4, 252.7), ("t", 252.7, 255.3), ("n", 255.3, 259.9),
      ("o", 259.9, 264.3), ("t", 264.3, 266.9), ("e", 266.9, 270.7)]


def _line(role="overline", rule_y=633.8):
    gs = [dm.GlyphNode(id="g%d" % k, page=1, rect=(x0, 631.4, x1, 639.4), text=t, cid=ord(t), glyphname=t,
                       fontname="OXSIMM+URWPalladioL-Roma", family="text", size=7.97,
                       tex=texmap.TexToken(t, "atom", None, "corpus"), matrix=(7.97, 0, 0, 7.97, x0, 633.6))
          for k, (t, x0, x1) in enumerate(_X)]
    rule = dm.RuleNode(id="r0", page=1, rect=(239.0, rule_y, 241.4, rule_y), role=role)
    return dm.LineNode(id="l", page=1, rect=(216.9, 631.4, 270.7, 639.4), type="text", glyphs=gs, rules=[rule])


def _text(line):
    return " ".join(dm.span_text(s) for s in line.spans)


def test_the_drawn_underscore_joins_the_word():
    assert _text(_line()) == r"image\_footnote"


def test_whatever_role_the_line_gave_it():
    assert _text(_line(role="underscore")) == r"image\_footnote"


def test_a_rule_above_the_letters_is_no_underscore():
    # an overline or a strike stands at x-height or above; it is not a character of the word
    assert "\\_" not in _text(_line(rule_y=637.0))
