r"""A word set as a script may hold an underscore: `V_{m\_STC}` in Times-Italic, 7 pt under a 10 pt line, stayed
prose as `\textit{Vm\_STC}` because the script-word rule took letters only."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

texmap = pytest.importorskip("pdfreader.texmap")
dm = pytest.importorskip("pdfreader.docmodel_six")


def _g(ch, x0, x1, size, font="T+Times-Italic"):
    base = 301.63 if size == 10 else 299.63
    tex = texmap.TexToken(r"\_", "atom", None, "corpus") if ch == "_" else texmap.UNKNOWN
    return dm.GlyphNode(id="g%s" % x0, page=1, rect=(x0, base - 2.17 if size == 10 else base - 1.52, x1,
                                                     base + 7.83 if size == 10 else base + 5.48),
                        text=ch, cid=0, glyphname=None, fontname=font, family="text", size=float(size), tex=tex,
                        matrix=(size, 0, 0, size, x0, base))


def _line(script):
    gs = [_g(c, 50.0 + 5 * k, 54.9 + 5 * k, 10, "T+Times-Roman") for k, c in enumerate("where")]
    gs.append(_g(" ", 75.0, 77.5, 10, "T+Times-Roman"))
    gs.append(_g("V", 82.7, 88.8, 10))
    x = 88.8
    for c in script:
        gs.append(_g(c, x, x + 3.5, 7))
        x += 3.5
    gs.append(_g(" ", x, x + 2.5, 10, "T+Times-Roman"))
    for k, c in enumerate("is"):
        gs.append(_g(c, x + 2.5 + 3 * k, x + 5.4 + 3 * k, 10, "T+Times-Roman"))
    line = dm.LineNode(id="l", page=1, rect=(50.0, 297.0, x + 9.0, 310.0), type="text", glyphs=gs)
    return [(s.kind, "".join(g.text for g in s.glyphs).strip()) for s in line.spans]


def test_the_script_with_an_underscore_is_maths():
    kinds = _line("m_STC")
    assert ("math", "Vm_STC") in kinds, kinds


def test_a_script_word_of_letters_still_is():
    kinds = _line("mSTC")
    assert ("math", "VmSTC") in kinds, kinds
