r"""A small-capital word with an umlaut is one small-capital word.

A name set as a capital and smaller capitals reads `\textsc{Schröder}`. The
letters were tested `isascii() and isupper()`, so the `Ö` ended the run and
the name read SCHRÖDER, full-size capitals: every letter a glyph finding.
A Latin capital with a diacritic is a capital; a Greek one is still none.
Stand-in glyphs at a reference list's sizes: 7.97 pt, then 6.38 pt (0.80).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import docmodel_six as dm
from pdfreader import structure
from pdfreader import texmap
from pdfreader.texmap import TexToken


def _word(letters, face="ABCDEF+NimbusRomNo9L-Regu"):
    out, x = [], 0.0
    for k, ch in enumerate(letters):
        size = 7.97 if k == 0 else 6.38
        w = 0.7 * size
        out.append(dm.GlyphNode(id=f"g{k}", page=1, rect=(x, 100.0, x + w, 100.0 + size),
                                text=ch, cid=-1, glyphname=ch, fontname=face, family="text",
                                size=size, tex=TexToken(None, "unknown", None, "none"),
                                matrix=(1, 0, 0, 1, x, 100.0)))
        x += w
    return out


def test_an_umlaut_stays_inside_the_word():
    assert dm._small_caps_word(_word("SCHRÖDER")) == r"\textsc{Schröder}"
    assert dm._small_caps_word(_word("MÜLLER")) == r"\textsc{Müller}"


def test_a_word_may_start_with_one():
    assert dm._small_caps_word(_word("ÖZIL")) == r"\textsc{Özil}"


def test_inside_maths_too():
    out = structure._merge_small_caps(_word("KNÖPPEL"))
    assert len(out) == 1 and r"\textsc{Knöppel}" in out[0].tex.latex


def test_a_greek_capital_is_no_latin_capital():
    assert texmap.latin_capital("Ö") and texmap.latin_capital("O")
    assert not texmap.latin_capital("Σ") and not texmap.latin_capital("ö")
