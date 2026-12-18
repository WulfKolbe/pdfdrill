r"""A number in the text's bold before significance stars is text; the stars stay maths.

A results table sets its best scores in the text face's bold and the stars in Computer Modern's symbols. The stars
touched the number, the number went into the maths, and read `$\mathbf{0.4888}^{\ast\ast\ast}$` -- `\mathbf` is
another bold than the page's. The faithful form is `\textbf{0.4888}${}^{\ast\ast\ast}$`."""
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")

BOLD = "ABCDEF+NimbusRomNo9L-Medi"


def _g(text, x0, x1, font, size, base, family="text", tex=None):
    return dm.GlyphNode(id=f"g{x0}", page=1, rect=(x0, base - 0.2 * size, x1, base + 0.7 * size), text=text, cid=-1,
                        glyphname=None, fontname=font, family=family, size=size,
                        tex=tex or texmap.TexToken(None, "unknown", None, "none"), matrix=(size, 0, 0, size, x0, base))


def _cell(x=336.93):
    # measured: 8.79 pt bold digits, 6.43 pt CMSY8 stars 3.5 pt above their baseline, no gap anywhere
    w = [4.4, 2.2, 4.4, 4.4, 4.4, 4.4]
    out = []
    for c, d in zip("0.6748", w):
        out.append(_g(c, x, x + d, BOLD, 8.79, 100.0))
        x += d
    for _ in range(3):
        out.append(_g("∗", x, x + 3.42, "ABCDEF+CMSY8", 6.43, 103.5, family="math-symbol",
                      tex=texmap.TexToken(r"\ast", "bin", None, "corpus")))
        x += 3.42
    return out


def _line(glyphs):
    xs = [g.rect for g in glyphs]
    return dm.LineNode(id="l0", page=1, type="text", rect=(min(r[0] for r in xs), min(r[1] for r in xs),
                                                           max(r[2] for r in xs), max(r[3] for r in xs)),
                       glyphs=glyphs)


def test_the_bold_number_is_prose_and_the_stars_are_maths():
    lead = [_g(c, 280.0 + 5.0 * k, 285.0 + 5.0 * k, "ABCDEF+NimbusRomNo9L-Regu", 8.79, 100.0)
            for k, c in enumerate("BERT")]
    spans = dm._spans_of(_line(lead + _cell()))
    kinds = [(s.kind, "".join(g.text for g in s.glyphs)) for s in spans]
    assert ("text", "0.6748") in kinds or any(k == "text" and t.endswith("0.6748") for k, t in kinds), kinds
    assert ("math", "∗∗∗") in kinds, kinds


def test_touching_spans_of_one_face_are_one_wrapper():
    assert dm._join_faces(r"\textbf{0}\textbf{.}\textbf{6748}") == r"\textbf{0.6748}"
    assert dm._join_faces(r"\textbf{Definition} \textbf{37.1.}") == r"\textbf{Definition 37.1.}"
