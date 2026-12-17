r"""An axis label whose scripts outnumber its bases is read as one formula.

lib:5eaca668d00e p12 labels an axis `\mathbb{E}[E_{\min}^{\mathrm{Cliff}} - E_{\min}^{\mathrm{GW}}]`, turned ninety
degrees. 11 of its 18 glyphs are the scripts, at 5.8 pt; measured at that size nothing on the line was a script, and the
stacked `min` and `Cliff` alternate in x-order: it read `$\mathbb{E}[E$ mCliinff $- E_{\min}^{\mathrm{GW}}$ ]`. The
line's size is its bases' size, and a subscript and a superscript word stacked on one base are scripts.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

texmap = pytest.importorskip("pdfreader.texmap")
dm = pytest.importorskip("pdfreader.docmodel_six")

# the label's glyphs as the page gives them: (text, cid, glyph, font, family, size, rect, matrix, tex)
_G = [
    ("E", 69, "E", "MSBM10", "ams-symbol", 8.24, (70.28, 558.6, 78.52, 564.1), (0, 8.24, -8.24, 0, 78.52, 558.6), ("\\mathbb{E}", "atom", "amssymb", "corpus")),
    ("[", 91, "bracketleft", "CMR17", "text-cm", 8.24, (70.28, 564.09, 78.52, 566.15), (0, 8.24, -8.24, 0, 78.52, 564.09), ("[", "atom", None, "corpus")),
    ("E", 69, "E", "CMMI12", "math-italic", 8.24, (70.28, 566.15, 78.52, 572.13), (0, 8.24, -8.24, 0, 78.52, 566.15), ("E", "atom", None, "corpus")),
    ("m", 109, "m", "CMR12", "text-cm", 5.77, (74.91, 572.13, 80.67, 576.83), (0, 5.77, -5.77, 0, 80.67, 572.13), (None, "unknown", None, "none")),
    ("C", 67, "C", "CMR12", "text-cm", 5.77, (69.76, 572.61, 75.53, 576.69), (0, 5.77, -5.77, 0, 75.53, 572.61), (None, "unknown", None, "none")),
    ("l", 108, "l", "CMR12", "text-cm", 5.77, (69.76, 576.69, 75.53, 578.26), (0, 5.77, -5.77, 0, 75.53, 576.69), (None, "unknown", None, "none")),
    ("i", 105, "i", "CMR12", "text-cm", 5.77, (74.91, 576.83, 80.67, 578.4), (0, 5.77, -5.77, 0, 80.67, 576.83), (None, "unknown", None, "none")),
    ("i", 105, "i", "CMR12", "text-cm", 5.77, (69.76, 578.26, 75.53, 579.83), (0, 5.77, -5.77, 0, 75.53, 578.26), (None, "unknown", None, "none")),
    ("n", 110, "n", "CMR12", "text-cm", 5.77, (74.91, 578.4, 80.67, 581.54), (0, 5.77, -5.77, 0, 80.67, 578.4), (None, "unknown", None, "none")),
    ("ff", 2, "ff", "CMR12", "text-cm", 5.77, (69.76, 579.83, 75.53, 583.12), (0, 5.77, -5.77, 0, 75.53, 579.83), ("ff", "atom", None, "corpus")),
    ("−", 21, "minus", "CMSY10", "math-symbol", 8.24, (70.28, 585.57, 78.52, 591.99), (0, 8.24, -8.24, 0, 78.52, 585.57), ("-", "atom", None, "corpus")),
    ("E", 69, "E", "CMMI12", "math-italic", 8.24, (70.28, 593.82, 78.52, 599.79), (0, 8.24, -8.24, 0, 78.52, 593.82), ("E", "atom", None, "corpus")),
    ("m", 109, "m", "CMR12", "text-cm", 5.77, (74.91, 599.79, 80.67, 604.5), (0, 5.77, -5.77, 0, 80.67, 599.79), (None, "unknown", None, "none")),
    ("G", 71, "G", "CMR12", "text-cm", 5.77, (69.76, 600.27, 75.53, 604.7), (0, 5.77, -5.77, 0, 75.53, 600.27), (None, "unknown", None, "none")),
    ("i", 105, "i", "CMR12", "text-cm", 5.77, (74.91, 604.5, 80.67, 606.07), (0, 5.77, -5.77, 0, 80.67, 604.5), (None, "unknown", None, "none")),
    ("W", 87, "W", "CMR12", "text-cm", 5.77, (69.76, 604.7, 75.53, 610.51), (0, 5.77, -5.77, 0, 75.53, 604.7), (None, "unknown", None, "none")),
    ("n", 110, "n", "CMR12", "text-cm", 5.77, (74.91, 606.07, 80.67, 609.2), (0, 5.77, -5.77, 0, 80.67, 606.07), (None, "unknown", None, "none")),
    ("]", 93, "bracketright", "CMR17", "text-cm", 8.24, (70.28, 610.8, 78.52, 612.86), (0, 8.24, -8.24, 0, 78.52, 610.8), ("]", "atom", None, "corpus")),
]


def _line(keep=lambda k: True):
    gs = [dm.GlyphNode(id="g%d" % k, page=1, rect=r, text=t, cid=c, glyphname=n, fontname="ABCDEF+" + f, family=fam,
                       size=z, tex=texmap.TexToken(*tex), matrix=m)
          for k, (t, c, n, f, fam, z, r, m, tex) in enumerate(_G) if keep(k)]
    return dm.LineNode(id="l", page=1, rect=(69.76, 558.6, 80.67, 612.86), type="text", glyphs=gs, rules=[],
                       rotated=True)


def _read(line):
    return [(s.kind, dm.span_text(s)) for s in line.spans]


def test_the_label_is_one_formula():
    assert _read(_line()) == [("math", r"$\mathbb{E}[E_{\min}^{\mathrm{Cliff}} - E_{\min}^{\mathrm{GW}}]$")]


def test_the_superscript_word_alone_is_a_script_too():
    # without the `min` under the first E the `Cliff` above it is still its superscript
    out = _read(_line(lambda k: k not in (3, 6, 8)))
    assert out == [("math", r"$\mathbb{E}[E^{\mathrm{Cliff}} - E_{\min}^{\mathrm{GW}}]$")]

