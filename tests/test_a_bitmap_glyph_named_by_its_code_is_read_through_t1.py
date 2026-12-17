r"""A bitmap font's glyph named after its code is read through TeX's T1 encoding.

dvips names the glyphs of a bitmap (Type 3) font after their codes, `a0` ..
`a255`, and writes no ToUnicode map. The reader then takes StandardEncoding as
the base: it answers ASCII below 128 and nothing for ü (252), ä (228), ö (246),
ß (255) or the fi ligature (28), which came as `(cid:252)` and were written
U+FFFD, so a German page lost every umlaut. A TeX font with a code from 128 is
a 256-slot font, and for Latin text that is T1 (Cork): Latin-1 would read 255
as ÿ. The table is `ec.enc`'s 256 names, copied.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import docmodel_six as dm
from pdfreader import texmap


class _G:
    def __init__(self, text, glyphname, family="text"):
        self.text = text
        self.glyphname = glyphname
        self.family = family
        self.tex = texmap.TexToken(None, "unknown", None, "none")


def test_the_umlauts_sharp_s_and_ligature_are_read():
    got = [dm._glyph_text(_G(f"(cid:{c})", f"a{c}")) for c in (252, 228, 246, 255, 28)]
    assert got == ["ü", "ä", "ö", "ß", "ﬁ"]


def test_the_table_is_t1_not_latin1():
    assert len(texmap.CORK_ENCODING) == 256
    assert texmap.CORK_ENCODING[255] == "germandbls"     # Latin-1: ÿ
    assert texmap.CORK_ENCODING[223] == "Germandbls"     # Latin-1: ß
    assert texmap.CORK_ENCODING[0x7F] == "hyphen"


def test_only_a_name_that_is_its_own_code():
    # another code's name, or a real glyph name, says nothing about T1
    assert dm._glyph_text(_G("(cid:252)", "a25")) == dm.UNKNOWN_GLYPH_CHAR
    assert dm._glyph_text(_G("(cid:252)", None)) == dm.UNKNOWN_GLYPH_CHAR
    assert texmap.cork_glyphname("udieresis", 252) is None


def test_a_t1_name_without_unicode_stays_unknown():
    # slot 23 is the compound-word mark, which has no character
    assert dm._glyph_text(_G("(cid:23)", "a23")) == dm.UNKNOWN_GLYPH_CHAR
