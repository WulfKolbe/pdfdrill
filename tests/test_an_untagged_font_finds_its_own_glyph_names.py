"""A font named without a subset tag finds its own /Differences glyph names.

`_font_glyph_names` keys each font by its /BaseFont with the subset tag cut off, and `_resolve_glyph` looks it up by
the name pdfplumber gives the font. pypdf's name keeps its leading "/": `ABCDEF+CMBX10` was keyed "CMBX10", but an
untagged `/CMBX10` was keyed "/CMBX10", so no untagged font ever found its names: the lookup fell back to the standard CM table, which is a
guess -- `(x)` drawn with an untagged CMEX10 read `{x}`.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
pypdf = pytest.importorskip("pypdf")
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject  # noqa: E402

from pdfdrill.commands import _font_glyph_names  # noqa: E402


def _font(base: str) -> DictionaryObject:
    enc = DictionaryObject({NameObject("/Type"): NameObject("/Encoding"),
                            NameObject("/Differences"): ArrayObject([NumberObject(40), NameObject("/parenleftbig"),
                                                                     NameObject("/parenrightbig")])})
    return DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject(base), NameObject("/Encoding"): enc})


def test_tagged_and_untagged_fonts_are_keyed_by_their_bare_name(tmp_path):
    w = pypdf.PdfWriter()
    page = w.add_blank_page(width=200, height=200)
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({
        NameObject("/F1"): w._add_object(_font("/CMEX10")),
        NameObject("/F2"): w._add_object(_font("/ABCDEF+CMBX10"))})})
    pdf = tmp_path / "a.pdf"
    with open(pdf, "wb") as fh:
        w.write(fh)
    names = _font_glyph_names(pdf)
    assert set(names) == {"CMEX10", "CMBX10"}, names
    # and the lookup by pdfplumber's font name reads the font's own names: with the "/" key it missed them and fell
    # back to the standard CMEX table, which put a brace where the font draws a parenthesis
    from pdfdrill import cid_glyphs
    from pdfdrill.commands import _resolve_glyph
    assert _resolve_glyph({"text": "(cid:40)x(cid:41)", "font": "CMEX10"}, names, cid_glyphs) == "(x)"
