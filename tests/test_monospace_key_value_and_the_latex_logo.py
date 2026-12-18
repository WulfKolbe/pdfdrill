r"""A monospace key=value keeps no blanks, and the LaTeX logo is `\LaTeX{}`.

A monospace space is a whole cell: `key=value` set in LMMono12 with 3.99 pt either side of the `=` in a 6.16 pt cell
read `\texttt{key = value}`. And the logo, an L, a raised smaller A, a T, a lowered E and an X, read as maths
`$\mathsf{L}^{\mathsf{A}}\!\mathsf{T}$` with its E on a line of its own. Boxes from such a page."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")


def _g(text, x0, x1, size, base, font):
    return dm.GlyphNode(id=f"g{x0}", page=1, rect=(x0, base - 0.25 * size, x1, base + 0.7 * size), text=text, cid=-1,
                        glyphname=text, fontname=font, family="text-cm", size=size,
                        tex=texmap.TexToken(text, "atom", None, "corpus"), matrix=(size, 0, 0, size, x0, base))


_MONO = "ABCDEF+LMMono12-Regular"


def test_a_gap_under_a_cell_is_no_space_in_monospace():
    word = [_g(c, 130.18 + 6.155 * k, 136.34 + 6.155 * k, 11.96, 600.0, _MONO) for k, c in enumerate("ut")]
    eq = _g("=", 146.48, 152.64, 11.96, 600.0, _MONO)
    b = _g("b", 156.62, 162.77, 11.96, 600.0, _MONO)
    assert dm._run_text_raw(word + [eq, b], word_gap=3.59) == "ut=b"


def test_a_whole_cell_is_a_space_in_monospace():
    a = _g("a", 100.0, 106.16, 11.96, 600.0, _MONO)
    b = _g("b", 112.32, 118.48, 11.96, 600.0, _MONO)
    assert dm._run_text_raw([a, b], word_gap=3.59) == "a b"


def test_touching_texttt_wrappers_are_one():
    assert dm._join_upright(r"\texttt{aspectratio}\texttt{=}\texttt{\{169\}}.") == r"\texttt{aspectratio=\{169\}}."


def test_the_latex_logo_is_one_word():
    sans, small = "ABCDEF+LMSans12-Regular", "ABCDEF+LMSans8-Regular"
    line = [_g("m", 74.41, 83.66, 11.96, 682.19, sans), _g("L", 94.64, 100.96, 11.96, 682.19, sans),
            _g("A", 96.67, 102.31, 7.97, 684.9, small), _g("T", 100.52, 108.5, 11.96, 682.19, sans),
            _g("X", 111.98, 119.72, 11.96, 682.19, sans)]
    e = [_g("E", 106.51, 113.48, 11.96, 679.54, sans)]
    out = dm._merge_latex_logo([line, e])
    assert [[g.text for g in grp] for grp in out] == [["m", r"\LaTeX{}"]]
    assert not dm._needs_maths(r"\LaTeX{}")


def test_an_escaped_brace_does_not_stop_the_wrapper():
    assert texmap.wrap_emphasis(r"titelbildcaption=\{", {_MONO}, [None], True) == r"\texttt{titelbildcaption=\{}"
    assert texmap.wrap_emphasis("equate 2}!Jz by", {"ABCDEF+CMTI10"}, [None], True) == "equate 2}!Jz by"


def test_the_pages_backslash_is_a_character():
    slash = _g("\\", 100.0, 106.16, 11.96, 600.0, _MONO)
    d = _g("d", 106.16, 112.32, 11.96, 600.0, _MONO)
    assert dm._run_text_raw([slash, d], word_gap=3.59) == r"\textbackslash{}d"
