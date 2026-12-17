r"""A blank glyph carries no ink and no LaTeX, so it is no part of a maths row.

Word sets a space glyph before a display that overlaps its first letter
(lib:4333fb33b38b p51's (2.10) and (2.11)). Measured as a part of the row, the
overlap read as a negative gap and the display opened `\!V_{OC}`.

A script is set well below its base (TeX at about 0.7 of the text, Word at
0.65). The same page's table head `w (S)`, 8.5 pt under a 9 pt caption, is not
the caption's scripts.
"""
import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
st = pytest.importorskip("pdfreader.structure")
texmap = pytest.importorskip("pdfreader.texmap")

_N = [0]


def _g(text, x0, x1, base, latex, kind="atom", size=10.0, family="math-italic"):
    _N[0] += 1
    return dm.GlyphNode(
        id="w%d" % _N[0], page=1, rect=(x0, base - 2.0, x1, base + 8.0),
        text=text, cid=0, glyphname=None, fontname="X+Times-Italic", family=family,
        size=size, tex=texmap.TexToken(latex, kind, None, "corpus"),
        matrix=(size, 0, 0, size, x0, base))


def _row(blank: bool):
    gs = [_g("V", 57.38, 63.49, 410.0, "V"),
          _g("≅", 75.94, 81.43, 410.0, r"\cong", "relation", family="math-symbol"),
          _g("W", 83.54, 89.65, 410.0, "W")]
    if blank:
        gs.insert(0, _g(" ", 56.0, 58.5, 410.0, None, "unknown", family="text"))
    return gs


def test_a_space_glyph_before_a_display_writes_no_negative_space():
    assert st.to_tex(_row(blank=True)) == st.to_tex(_row(blank=False))
    assert r"\!" not in (st.to_tex(_row(blank=True)) or "")


def test_a_glyph_near_its_rows_size_is_no_script():
    caption = [_g("T", 0, 6, 100.0, "T", size=9.0, family="text") for _ in range(5)]
    assert not dm._script_beside_its_base(_g("w", 0, 5, 90.0, "w", size=8.5), caption, [], 10.0)
    assert dm._script_beside_its_base(_g("w", 0, 5, 96.0, "w", size=6.3), caption, [], 10.0)
