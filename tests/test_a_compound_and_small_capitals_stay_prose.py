r"""A hyphenated word after maths stays prose, and small capitals are no scripts.

`$\lambda$-fast überall` read `$\lambda-fast$`: the text hyphen and the word touched the `\lambda` and passed as a
short variable run. And a bibliography's faked small capitals (`Tong`: a capital, then three smaller capitals on its
baseline) read as a base with scripts, `$\text{\textsc{Tong}}$`."""
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")


def _g(text, x0, x1, font, size, base, family="text"):
    return dm.GlyphNode(id=f"g{x0}", page=1, rect=(x0, base - 0.2 * size, x1, base + 0.7 * size), text=text, cid=-1,
                        glyphname=None, fontname=font, family=family, size=size,
                        tex=texmap.project(family, None, -1, font) if family != "text" else
                        texmap.TexToken(None, "unknown", None, "none"), matrix=(size, 0, 0, size, x0, base))


def _line(glyphs):
    xs = [g.rect for g in glyphs]
    return dm.LineNode(id="l0", page=1, type="text", rect=(min(r[0] for r in xs), min(r[1] for r in xs),
                                              max(r[2] for r in xs), max(r[3] for r in xs)), glyphs=glyphs)


def _kinds(line):
    return [(s.kind, "".join(g.text for g in s.glyphs)) for s in dm._spans_of(line)]


def test_a_hyphenated_word_after_maths_is_prose():
    dv = "ABCDEF+DejaVuSerif"
    lam = _g("\U0001d706", 526.6, 534.3, "ABCDEF+LatinModernMath-Regular", 13.1, 500.0, family="unicode-math")
    lam = replace(lam, tex=texmap.TexToken(r"\lambda", "atom", None, "unicode"))
    word = [_g(c, x0, x1, dv, 10.9, 500.0) for c, x0, x1 in
            (("-", 534.3, 537.9), ("f", 537.9, 541.8), ("a", 541.8, 548.2), ("s", 548.2, 553.7), ("t", 553.7, 558.0))]
    lead = [_g(c, 508.6 + 5.0 * k, 513.6 + 5.0 * k, dv, 10.9, 500.0) for k, c in enumerate("sie")]
    kinds = _kinds(_line(lead + [lam] + word))
    assert ("math", "\U0001d706") in kinds and ("math", "\U0001d706-fast") not in kinds


def test_small_capitals_on_their_capitals_baseline_are_no_scripts():
    nim = "ABCDEF+NimbusRomNo9L-Regu"
    name = [_g("T", 449.0, 454.0, nim, 7.97, 231.86)] + [
        _g(c, 454.4 + 4.6 * k, 458.8 + 4.6 * k, nim, 6.38, 231.86) for k, c in enumerate("ONG")]
    after = [_g(c, 470.0 + 4.5 * k, 474.5 + 4.5 * k, nim, 7.97, 231.86) for k, c in enumerate("Y.:")]
    lead = [_g(c, 420.0 + 4.0 * k, 424.0 + 4.0 * k, nim, 7.97, 231.86) for k, c in enumerate("M.,")]
    assert all(k == "text" for k, _ in _kinds(_line(lead + name + after)))

