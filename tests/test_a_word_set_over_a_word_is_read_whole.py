r"""Two words stacked letter for letter are each one word (2507.21892 p6: `tokens` over `tokens` in a fraction read
`\text{toke}\text{ns}` and `\text{tok}\text{ens}`): a run of letters follows its own baseline, past the other row."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
structure = pytest.importorskip("pdfreader.structure")
texmap = pytest.importorskip("pdfreader.texmap")


def _g(ch, x0, x1, base):
    return dm.GlyphNode(id="g%s%s" % (x0, base), page=1, rect=(x0, base - 2.0, x1, base + 7.0), text=ch, cid=0,
                        glyphname=ch, fontname="ABC+NimbusRomNo9L-Regu", family="text", size=9.96,
                        tex=texmap.UNKNOWN, matrix=(9.96, 0, 0, 9.96, x0, base))


def test_two_stacked_words_are_two_words():
    upper = [("t", 291.02, 293.79), ("o", 293.79, 298.77), ("k", 298.77, 303.75), ("e", 303.65, 308.08),
             ("n", 308.08, 313.06), ("s", 313.06, 316.93)]
    lower = [("t", 281.61, 284.38), ("o", 284.38, 289.36), ("k", 289.36, 294.34), ("e", 294.24, 298.67),
             ("n", 298.67, 303.65), ("s", 303.65, 307.52)]
    gs = sorted([_g(c, a, b, 209.56) for c, a, b in upper] + [_g(c, a, b, 195.02) for c, a, b in lower],
                key=lambda g: g.rect[0])
    words = sorted(g.text for g in structure._merge_operator_runs(gs) if len(g.text) > 1)
    assert words == ["tokens", "tokens"]


def test_a_raised_letter_between_two_letters_keeps_its_place():
    def g(ch, x0, x1, base, size):
        return dm.GlyphNode(id="l%s" % x0, page=1, rect=(x0, base - 0.2 * size, x1, base + 0.7 * size), text=ch,
                            cid=0, glyphname=ch, fontname="ABC+CMR10", family="text", size=size,
                            tex=texmap.UNKNOWN, matrix=(size, 0, 0, size, x0, base))
    gs = [g("L", 100.0, 106.25, 500.0, 9.96), g("A", 103.4, 108.4, 502.2, 7.0), g("T", 106.5, 113.7, 500.0, 9.96),
          g("E", 112.1, 118.9, 497.8, 9.96), g("X", 118.3, 125.8, 500.0, 9.96)]
    out = "".join(x.text for x in structure._merge_operator_runs(gs))
    assert out.index("A") < out.index("T"), out
