r"""Script glyphs grouped into a neighbouring row go back to the row the content stream places them in:
2103.01507 p370 `\mathcal{F}_{(EY)_f/N'}`, p115 `V_g^{-V_q^-}`, lib:cf848287cc59 p282's table."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import docmodel_six as dm
from pdfreader.texmap import TexToken

SPAN = 10.0


def g(text, x, base, size, stream, w=None):
    w = w or 0.5 * size
    return dm.GlyphNode(
        id=f"g{stream}", page=1, rect=(x, base - 0.2 * size, x + w, base + 0.8 * size),
        text=text, cid=0, glyphname=text, fontname="F", family="math-italic", size=size,
        tex=TexToken(text, "atom", None, "t"), matrix=(1, 0, 0, 1, x, base), stream=stream)


def texts(groups):
    return ["".join(x.text for x in sorted(r, key=lambda x: x.rect[0])) for r in groups]


def test_a_run_between_two_glyphs_of_one_row_goes_back_to_it():
    row = [g("F", 100, 500, 10, 1), g("f", 105, 496, 7, 2), g("X", 120, 500, 10, 5)]
    stray = [g("/", 108.5, 496, 7, 3), g("N", 112, 496, 7, 4)]
    groups = [row, stray]
    assert dm._return_sandwiched_runs(groups, SPAN) == 1
    assert texts(groups) == ["Ff/NX", ""]


def test_a_run_that_ends_its_row_is_the_script_of_the_last_glyph():
    r"""`Hermitian operators` above `D : \mathscr{H}_{N^2}`: the last `N^2` was in the row above."""
    above = [g(c, 100 + 5 * n, 512, 9.4, 1 + n) for n, c in enumerate("Hermitian")]
    row = [g("D", 100, 500, 9.4, 20), g("H", 126, 500, 9.4, 21, w=6)]
    run = [g("N", 132, 498, 7, 22), g("2", 135.6, 500, 5, 23)]
    groups = [above + run, row, [g("b", 100, 480, 9.4, 24)]]
    assert dm._return_sandwiched_runs(groups, SPAN) == 1
    assert texts(groups)[:2] == ["Hermitian", "DHN2"]


def test_a_run_ends_where_the_rows_own_full_size_glyphs_begin():
    r"""`of E_{III}`: `II` stood in the row above, whose next cell `1 \leftrightarrow` the stream goes on with."""
    row = [g("o", 100, 500, 9.4, 1), g("E", 110, 500, 9.4, 2, w=6), g("I", 116, 498, 7, 3, w=3)]
    above = [g("e", 100, 509, 9.4, 0), g("I", 119, 498, 7, 4, w=3), g("I", 122, 498, 7, 5, w=3),
             g("1", 160, 506, 9.4, 6), g("=", 170, 506, 9.4, 7)]
    groups = [above, row]
    assert dm._return_sandwiched_runs(groups, SPAN) == 1
    assert texts(groups) == ["e1=", "oEIII"]


def test_a_small_row_of_its_own_stays():
    """A footnote line under the text: small, next in the stream, but not beside the last glyph."""
    row = [g("a", 100, 500, 10, 1), g("b", 300, 500, 10, 2)]
    note = [g(c, 100 + 4 * n, 488, 7, 3 + n) for n, c in enumerate("note")]
    groups = [row, note]
    assert dm._return_sandwiched_runs(groups, SPAN) == 0
    assert texts(groups) == ["ab", "note"]
