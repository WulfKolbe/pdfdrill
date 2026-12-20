r"""A script capital set LARGER than its body, on the body's baseline, is the body's letter (lib:81173ff3c8a2 p220).

mathptmx loads Zapf Chancery as `\mathcal` scaled 1.124: the book sets `R(\mathcal{H}) = (0, ...)` with its H at
12.26 pt beside a 10.91 pt body, all on one baseline. At its own size the structure pass refused every formula that
held one beside a bracket, and the flat fallback wrote `R(H )`: the face gone, and with it the scripts of the whole
formula (`HC` for `\mathcal{H}_{\mathcal{C}}`). The glyphs below are the page's own records.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")

ITALIC, CMR, CHANCERY = "Times-Italic", "EGYAWT+CMR10", "SSJURV+ZapfChancery-MediumItalic"
BASE, BODY = 633.96, 10.91
_N = [0]


def _g(text, x0, x1, font, family, latex=None, size=BODY, y0=631.23, y1=642.14):
    _N[0] += 1
    tex = texmap.TexToken(latex, "atom", None, "corpus") if latex else texmap.UNKNOWN
    return dm.GlyphNode(
        id="g%d" % _N[0], page=1, rect=(x0, y0, x1, y1),
        text=text, cid=ord(text), glyphname=text if text.isalpha() else None, fontname=font, family=family,
        size=size, tex=tex, matrix=(size, 0, 0, size, x0, BASE))


def _line(h_size):
    gs = [_g("R", 224.64, 231.30, ITALIC, "text", y0=631.59, y1=642.50),
          _g("(", 231.36, 235.60, CMR, "text-cm", "("),
          _g("H", 235.56, 243.90, CHANCERY, "script", r"\mathcal{H}", size=h_size, y0=632.16, y1=644.42),
          _g(")", 246.24, 250.48, CMR, "text-cm", ")"),
          _g("=", 252.96, 261.45, CMR, "text-cm", "="),
          _g("(", 264.0, 268.24, CMR, "text-cm", "("),
          _g("0", 268.3, 273.75, "Times-Roman", "text", "0"),
          _g(")", 273.8, 278.04, CMR, "text-cm", ")")]
    return dm.LineNode(id="l1", page=1, rect=(224.0, 628.0, 280.0, 646.0), type="text", glyphs=gs)


def test_the_chancery_capital_is_read_in_its_formula():
    texts = " ".join(dm.span_reading_text(sp) for sp in _line(12.26).spans)
    assert r"R(\mathcal{H}" in texts and "R(H" not in texts, texts


def test_it_takes_the_body_size():
    assert dm._script_face_on_its_baseline(_line(12.26)).glyphs[2].size == pytest.approx(BODY, abs=0.05)


def test_a_much_larger_one_keeps_its_own_size():
    assert dm._script_face_on_its_baseline(_line(14.5)).glyphs[2].size == pytest.approx(14.5)
