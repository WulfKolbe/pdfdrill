"""
A root keeps its index, and a fraction under its bar keeps its rule (B2c).

lib:6d90e8d27b8b p174 prints `x(t) = \\sqrt[3]{c - \\frac{3}{4}t^4} - 1`. The
vinculum is an overline, so `_merge_overlines` built the root, and it built
the body with NO rules: the digits 3 and 4 went into the root, the fraction
bar stayed outside with nothing above or below it, and the whole display was
refused. Once built, the index 3 hung on the glyph before it: `=^{3}`.

Judge (pin ed6eb5d) on the page: 0.0221 -> 0.0206. MathPix reads
`\\sqrt[3]{c-\\frac{3}{4} t^{4}}-1`. The span is the page's own, frozen.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import structure as S
from pdfreader.docmodel_six import GlyphNode, RuleNode
from pdfreader.texmap import TexToken

FIX = Path(__file__).parent / "fixtures" / "cube_root_over_a_fraction.span.json"


def _tup(v):
    return tuple(v) if isinstance(v, list) else v


def _span():
    d = json.loads(FIX.read_text())
    glyphs = []
    for g in d["glyphs"]:
        g = {k: _tup(v) for k, v in g.items()}
        g["tex"] = TexToken(*g["tex"])
        glyphs.append(GlyphNode(**g))
    rules = [RuleNode(**{k: _tup(v) for k, v in r.items()}) for r in d["rules"]]
    return glyphs, rules


def test_the_span_is_the_one_the_test_claims():
    glyphs, rules = _span()
    assert any(g.glyphname == "radicalBig" for g in glyphs)
    assert sorted(r.role for r in rules) == ["fraction", "overline"]


def test_the_cube_root_over_a_fraction_is_read():
    tex = S.to_tex(*_span())
    assert tex is not None, "the display is refused again"
    # `\tfrac`: the page sets the 3/4 in text style; a root's body keeps the
    # style around it (B11, 6d90 p174 0.0147 -> 0.0110)
    assert r"\sqrt[3]{c - \tfrac{3}{4} t^{4}}" in tex
    assert "=^{3}" not in tex


def test_a_root_that_begins_with_a_limit_stands_on_the_row():
    r"""`\\|x\\| = \\sqrt{\\sum_{I\\in W} x}`: the sum's lower limit begins left of the sum, the root took its size and its
    baseline from the `I`, and became an index of the `=`."""
    def g(i, t, name, x0, x1, size, base, tok, family="math-italic"):
        return GlyphNode(id="g%d" % i, page=1, rect=(x0, base - 2, x1, base + size - 2), text=t, cid=i, glyphname=name,
                         fontname="CMMI10", family=family, size=size, tex=tok, matrix=(1, 0, 0, 1, x0, base),
                         upright=True, stream=i)
    atom = lambda t: TexToken(t, "atom", None, "corpus")
    glyphs = [g(0, "=", "equal", 151.5, 158.5, 9.0, 625.7, atom("=")),
              g(1, "s", "radicalBigg", 161.0, 168.4, 9.0, 638.0, TexToken(r"\sqrt", "rule", None, "corpus"), "math-extension"),
              g(2, "I", "I", 168.4, 170.9, 6.3, 614.1, atom("I")),
              g(3, "X", "summationdisplay", 168.5, 181.1, 9.0, 634.2, TexToken(r"\sum", "bigop", None, "corpus"), "math-extension"),
              g(4, "W", "W", 176.0, 180.9, 6.3, 614.1, atom("W")),
              g(5, "x", "x", 189.2, 193.4, 9.0, 625.7, atom("x"))]
    rule = RuleNode(id="r", page=1, rect=(168.4, 638.2, 207.4, 638.2), role="overline")
    tex = S.to_tex(glyphs, [rule])
    assert tex is not None and "_{\\sqrt" not in tex and tex.replace(" ", "").startswith("=\\sqrt{"), tex
