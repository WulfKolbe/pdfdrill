r"""A number after a relation is its operand even when the page draws the spaces around it as glyphs and the prose
runs on in the same font (Word's `$\varsigma \rightarrow$ 0 to obtain`, where the `0` stayed in the prose)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

texmap = pytest.importorskip("pdfreader.texmap")
dm = pytest.importorskip("pdfreader.docmodel_six")


def _g(ch, x0, x1, font, tex=None, name=None, fam="text"):
    return dm.GlyphNode(id="g%s" % x0, page=1, rect=(x0, 100.0, x1, 110.0), text=ch, cid=0, glyphname=name,
                        fontname=font, family=fam, size=11.0,
                        tex=texmap.TexToken(tex, "atom", None, "corpus") if tex else texmap.UNKNOWN,
                        matrix=(11.0, 0, 0, 11.0, x0, 102.0))


def _spans(tail):
    gs = [_g("l", 96.1, 99.2, "B+Times-Roman"), _g("e", 99.2, 104.1, "B+Times-Roman"),
          _g("t", 104.1, 107.1, "B+Times-Roman"), _g(" ", 107.1, 109.9, "B+Times-Roman"),
          _g("ς", 109.9, 114.7, "A+SymbolItalic", r"\varsigma", "sigma1", "math-italic"),
          _g(" ", 116.1, 118.8, "B+Times-Roman"),
          _g("→", 118.8, 129.7, "C+Symbol", r"\rightarrow", "arrowright", "math-symbol")]
    x = 129.7
    for ch in tail:
        gs.append(_g(ch, x, x + 2.75 if ch == " " else x + 5.0, "C+Symbol" if ch in " 0" and x < 140 else "B+Times-Roman"))
        x = gs[-1].rect[2]
    line = dm.LineNode(id="l", page=1, rect=(96.1, 100.0, x, 110.0), type="text", glyphs=gs)
    return [(s.kind, "".join(g.text for g in s.glyphs).strip()) for s in line.spans]


def test_the_number_joins_the_arrow():
    kinds = _spans(" 0 to")
    assert any(k == "math" and t.endswith("0") for k, t in kinds), kinds
    assert ("text", "to") in kinds, kinds


def test_a_word_after_the_arrow_stays_prose():
    kinds = _spans(" so")
    assert not any(k == "math" and t.endswith("so") for k, t in kinds), kinds


def test_a_number_glued_to_a_word_stays_prose():
    kinds = _spans(" 2nd")
    assert not any(k == "math" and "2" in t for k, t in kinds), kinds
