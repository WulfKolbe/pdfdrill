r"""Word's SymbolItalic names its Greek by the Latin code (lib:2ffb2566c9f4 p78: `q` is theta, `V` final sigma), and
a word between two such letters, behind a space Word draws as a glyph, stays prose."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

texmap = pytest.importorskip("pdfreader.texmap")
dm = pytest.importorskip("pdfreader.docmodel_six")


@pytest.mark.parametrize("name, out", [("q", ("theta", "θ")), ("V", ("sigma1", "ς")),
                                       ("f", ("phi", "φ")), ("e", ("epsilon", "ε")),
                                       ("j", ("phi1", "ϕ"))])
def test_the_code_is_the_greek_letter(name, out):
    assert texmap.symbol_letter("HJNDCA+SymbolItalic", name) == out


def test_another_font_keeps_its_letters():
    assert texmap.symbol_letter("ABC+Times-Italic", "q") is None
    assert texmap.symbol_letter("ABC+Symbol", "theta") is None


def test_symbol_italic_takes_symbol_s_commands():
    assert texmap.project("text", "theta", 113, "HJNDCA+SymbolItalic").latex == r"\theta"


def _g(ch, x0, x1, font, math):
    tex = texmap.TexToken({"φ": r"\phi", "θ": r"\theta"}.get(ch, ch if ch in ",." else None),
                          "atom", None, "corpus") if ch.strip() else texmap.UNKNOWN
    g = dm.GlyphNode(id="g%s" % x0, page=1, rect=(x0, 100.0, x1, 110.0), text=ch, cid=0, glyphname=None,
                     fontname=font, family="text", size=11.0, tex=tex, matrix=(11.0, 0, 0, 11.0, x0, 102.0))
    return g


def test_a_word_between_drawn_spaces_stays_prose():
    cells = [("φ", 121.35, 127.08, "A+SymbolItalic"), (",", 127.08, 129.83, "B+Times-Roman"),
             (" ", 129.83, 132.58, "B+Times-Roman"), ("a", 132.58, 137.46, "B+Times-Roman"),
             ("n", 137.46, 142.96, "B+Times-Roman"), ("d", 142.96, 148.46, "B+Times-Roman"),
             (" ", 148.46, 151.21, "B+Times-Roman"), ("θ", 151.21, 156.94, "A+SymbolItalic"),
             (".", 156.94, 159.69, "B+Times-Roman")]
    gs = [_g(c, a, b, f, "Symbol" in f) for c, a, b, f in cells]
    line = dm.LineNode(id="l", page=1, rect=(121.35, 100.0, 159.69, 110.0), type="text", glyphs=gs)
    kinds = [(s.kind, "".join(g.text for g in s.glyphs).strip()) for s in line.spans]
    assert ("text", "and") in [(k, t.strip(", ")) for k, t in kinds if k == "text"], kinds



def test_a_closing_bracket_before_drawn_prose_closes_its_formula():
    def g(ch, x0, x1, font, tex):
        return dm.GlyphNode(id="c%s" % x0, page=1, rect=(x0, 100.0, x1, 110.0), text=ch, cid=0, glyphname=None,
                            fontname=font, family="math-symbol" if font.startswith("A+") else "text", size=11.0,
                            tex=texmap.TexToken(tex, "atom", None, "corpus") if tex else texmap.UNKNOWN,
                            matrix=(11.0, 0, 0, 11.0, x0, 102.0))
    gs = [g("(", 100.0, 103.66, "A+Symbol", "("), g("\u03c6", 103.66, 109.39, "A+SymbolItalic", r"\phi"),
          g(")", 110.0, 113.66, "B+Times-Roman", ")"), g(",", 113.66, 116.41, "B+Times-Roman", ","),
          g(" ", 116.41, 119.16, "B+Times-Roman", None), g("w", 119.16, 127.10, "B+Times-Roman", None),
          g("e", 127.10, 131.98, "B+Times-Roman", None)]
    line = dm.LineNode(id="l", page=1, rect=(100.0, 100.0, 131.98, 110.0), type="text", glyphs=gs)
    maths = ["".join(x.text for x in s.glyphs) for s in line.spans if s.kind == "math"]
    assert any(m.rstrip().endswith(")") for m in maths), [(s.kind, "".join(x.text for x in s.glyphs)) for s in line.spans]
