r"""A capital of a script face on the line's own baseline is no script (held-out lib:45f88c7592a6 p159).

The book sets `\mathscr{O}` in Harman-Script at 7.97 pt beside a 9.96 pt body, on the body's baseline; read as
maths at its own size it was `{}^{\mathscr{O}}`, a superscript of nothing.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")

TEXT, SCRIPT = "ABCDEF+SFRM1000", "ABCDEF+Harman-Script"
_N = [0]


def _g(text, x0, w, font, family, latex=None, size=9.963, base=678.73):
    _N[0] += 1
    tex = texmap.TexToken(latex, "atom", None, "corpus") if latex else texmap.UNKNOWN
    return dm.GlyphNode(
        id="g%d" % _N[0], page=1, rect=(x0, base - 2.0, x0 + w, base + size - 2.0),
        text=text, cid=0, glyphname=None, fontname=font, family=family,
        size=size, tex=tex, matrix=(size, 0, 0, size, x0, base))


def _line(script_base):
    gs, x = [], 100.0
    for ch in "over":
        gs.append(_g(ch, x, 4.5, TEXT, "text"))
        x += 4.5
    gs.append(_g("O", x + 3.3, 6.0, SCRIPT, "script", r"\mathscr{O}", size=7.97, base=script_base))
    x += 12.0
    for ch in "the":
        gs.append(_g(ch, x + 3.3, 4.5, TEXT, "text"))
        x += 4.5
    return dm.LineNode(id="l1", page=1, rect=(100.0, 670.0, x + 8.0, 690.0), type="text", glyphs=gs)


def test_a_script_capital_on_the_baseline_takes_the_body_size():
    texts = " ".join(dm.span_reading_text(sp) for sp in _line(678.73).spans)
    assert r"$\mathscr{O}$" in texts and "{}^" not in texts, texts


def test_a_raised_one_keeps_its_own_size():
    ln = _line(682.5)
    assert dm._script_face_on_its_baseline(ln).glyphs[4].size == pytest.approx(7.97)
