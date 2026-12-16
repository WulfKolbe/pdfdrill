r"""Letters the page prints upright inside an italic sentence (a theorem's body) are `\textup`: `\text` takes the
surrounding italic (lib:58b03e9a7cdb p263's `W^{1,2}_{loc}`, 1001850 p219's `Hom`), and `\mathrm` would set
Computer Modern where the page sets its own face. Upright prose keeps `\text`."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")
_N = [0]


def _g(text, x0, font, family="text", latex=None):
    _N[0] += 1
    tex = texmap.TexToken(latex, "atom", None, "corpus") if latex else texmap.UNKNOWN
    return dm.GlyphNode(id="g%d" % _N[0], page=1, rect=(x0, 100.0, x0 + 5.0, 110.0), text=text, cid=0,
                        glyphname=None, fontname=font, family=family, size=10.0, tex=tex,
                        matrix=(10.0, 0, 0, 10.0, x0, 108.0))


def _line(font):
    words = [_g(ch, 100.0 + 5 * i, font) for i, ch in enumerate("Thenmuis")]
    text = dm.Span(id="s1", kind="text", rect=(100.0, 100.0, 140.0, 110.0), glyphs=words)
    maths = dm.Span(id="s2", kind="math", rect=(145.0, 100.0, 160.0, 110.0),
                    glyphs=[_g("Hom", 145.0, "ABC+NimbusRomNo9L-Regu", latex=r"\text{Hom}")])
    return [text, maths]


def test_an_upright_word_in_an_italic_sentence_is_textup():
    out = dm._join_span_texts(_line("ABC+NimbusRomNo9L-ReguItal"))
    assert r"\textup{Hom}" in out and r"\text{Hom}" not in out, out


def test_an_upright_word_in_upright_prose_keeps_text():
    out = dm._join_span_texts(_line("ABC+NimbusRomNo9L-Regu"))
    assert r"\text{Hom}" in out, out


def test_a_hyphen_in_an_italic_sentence_keeps_text():
    """The hyphen there is the italic face's own glyph."""
    sps = _line("ABC+NimbusRomNo9L-ReguItal")
    sps[1].glyphs[0] = _g("-", 145.0, "ABC+NimbusRomNo9L-ReguItal", latex=r"\text{-}")
    out = dm._join_span_texts(sps)
    assert r"\text{-}" in out and r"\textup" not in out, out
