r"""`(mod 8)` after a relation is one maths glyph (held-out lib:5fd87021b5be p166).

The page sets `2 + 2 \equiv 4 \pmod{8},` with the bracket, the word and the figures in CMR10: by font only
`\equiv` was maths, and the row was read `2 $+ 2 \equiv 4$ (mod $8),$`.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")

CMR, CMSY, CMMI = "ABCDEF+CMR10", "ABCDEF+CMSY10", "ABCDEF+CMMI10"
_N = [0]


def _g(text, x0, w, font, family, latex=None, size=9.963, base=378.7):
    _N[0] += 1
    tex = texmap.TexToken(latex, "atom", None, "corpus") if latex else texmap.UNKNOWN
    return dm.GlyphNode(
        id="g%d" % _N[0], page=1, rect=(x0, base - 2.0, x0 + w, base + size - 2.0),
        text=text, cid=0, glyphname=None, fontname=font, family=family,
        size=size, tex=tex, matrix=(size, 0, 0, size, x0, base))


def _row(after_mod):
    gs = [_g("2", 100.0, 5.0, CMR, "text-cm", "2"), _g("≡", 108.0, 7.8, CMSY, "math-symbol", r"\equiv"),
          _g("4", 118.0, 5.0, CMR, "text-cm", "4")]
    x = 135.0
    for ch in "(mod" + after_mod + ")":
        gs.append(_g(ch, x, 4.5, CMR, "text-cm", ch))
        x += 4.5
    gs.append(_g(",", x, 2.8, CMMI, "math-italic", ","))
    return dm.LineNode(id="l1", page=1, rect=(100.0, 376.0, x + 3.0, 388.0), type="text", glyphs=gs)


def test_mod_in_brackets_after_a_relation_is_pmod():
    ln = dm._with_pmod(_row("8"))
    tex = [g.tex.latex for g in ln.glyphs]
    assert r"(\operatorname{mod}\mkern6mu 8)" in tex and "m" not in [g.text for g in ln.glyphs]


def test_a_point_after_the_word_is_not_pmod():
    """1511.08771 p110 prints `(mod. 4)`"""
    ln = _row(".4")
    assert dm._with_pmod(ln) is ln


def test_a_made_glyph_is_found_in_its_cell():
    """a table cell cuts its line's spans by glyph identity; the made `(mod 8)` stands for six glyphs of the line"""
    row = _row("8")
    made = [g for g in dm._with_pmod(row).glyphs if getattr(g, "_from", ())]
    assert len(made) == 1
    cell = {id(g) for g in row.glyphs}
    assert dm._in_cell(made[0], cell) and not dm._in_cell(made[0], {id(row.glyphs[0])})
