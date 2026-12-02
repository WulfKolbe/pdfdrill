r"""A fraction set in script-size numerals is `\tfrac`, not `\frac`.

T-0156, found by inkdrill-10 on lib:6d90e8d27b8b p174: that page's fractions
are text style inside a display line, with CMR6/CMMI6 numerals, and our
`\frac` sets them display-size. The glyph findings on those numerals are
correct — the numbers really are the wrong size in our rendering.

THE SIZE OF THE NUMERALS IS THE EVIDENCE. Measured on p174: the page's
dominant type size is 9.6, the fractions' numerals are 6.7, and the glyphs
beside each fraction are 9.6. 6.7/9.6 = 0.70, which is CMR6 against a 9.6 pt
line.

MEASURED over the 24 board-14 extracts: 118 fractions, of which **49** carry
script-size numerals —

    lib:6d90e8d27b8b p174   50 fractions   42 tfrac
    lib:c57ac038ae5f p293   12              4
    lib:3fe71b4ef018 p328   17              1
    0864 p4                  1              1
    lib:4859edad9294 p1287   1              1
    six further pages                       0

TWO THINGS THE COUNT HAD TO LEARN, because the first two versions of it were
wrong in opposite directions.

A fraction inside a SUPERSCRIPT also has small numerals — the whole
subexpression is small. So the test cannot be "numerals smaller than the
page": that version counted 51 and could not see the difference at all. It
has to be "numerals smaller than the fraction's own NEIGHBOURS, which are
full size".

And the neighbour has to be the NEAREST one, not the largest within reach. A
nested inner fraction (p174 has one, numerals at 4.8 inside an outer at 6.7)
finds a full-size glyph a few em away and counts itself. Nearest-neighbour
gives 49 `\tfrac` and 2 inside a script, and those 2 are exactly the nested
cases. It matters: an inner fraction INHERITS its style, so only the
outermost may be marked — `\tfrac` inside a `\tfrac` would force textstyle
where the context is already script, making the inner one too big.

`\tfrac` needs `amsmath`, which the judge's setter preamble loads
(`judge.py:936-937`, `\usepackage{amsmath,amssymb,amsfonts}`).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

S = pytest.importorskip("pdfreader.structure")
D = pytest.importorskip("pdfreader.docmodel_six")
from pdfreader.texmap import UNKNOWN


def _g(x0, size, text="1"):
    return D.GlyphNode(
        id="g%s" % x0, page=1, rect=(x0, 100.0, x0 + size * 0.5, 100.0 + size),
        text=text, cid=0, glyphname=None, fontname="ABC+CMR10",
        family="math-italic", size=size, tex=UNKNOWN,
        matrix=(size, 0, 0, size, x0, 100.0))


def test_script_size_numerals_beside_full_size_text_are_a_tfrac():
    """p174's shape: numerals 6.7, the glyph beside the fraction 9.6."""
    assert S._is_text_style([_g(10.0, 6.7)], [_g(10.0, 6.7)],
                            [_g(0.0, 9.6)], 9.6, 0) is True


def test_full_size_numerals_are_an_ordinary_frac():
    assert S._is_text_style([_g(10.0, 9.6)], [_g(10.0, 9.6)],
                            [_g(0.0, 9.6)], 9.6, 0) is False


def test_a_nested_fraction_is_not_marked():
    """Depth is the nesting: an inner fraction inherits the outer's style,
    and `\tfrac` inside a `\tfrac` would make it too big."""
    assert S._is_text_style([_g(10.0, 4.8)], [_g(10.0, 4.8)],
                            [_g(0.0, 6.7)], 6.7, 1) is False


def test_the_nearest_neighbour_decides_not_the_largest():
    """A nested inner fraction finds a full-size glyph a few em away. The
    near neighbour is small, so the fraction is script context, not tfrac."""
    near, far = _g(12.0, 6.7), _g(200.0, 9.6)
    assert S._is_text_style([_g(20.0, 4.8)], [_g(20.0, 4.8)],
                            [near, far], 9.6, 0) is False


def test_a_fraction_with_no_neighbour_abstains():
    """Nothing to compare against: the ordinary `\frac` is kept."""
    assert S._is_text_style([_g(10.0, 6.7)], [_g(10.0, 6.7)], [], 9.6, 0) is False


def test_an_empty_fraction_abstains():
    assert S._is_text_style([], [], [_g(0.0, 9.6)], 9.6, 0) is False


def test_an_inner_fraction_at_full_size_is_a_dfrac():
    """held-out lib:7e9f02b4f39f p287: `\\frac{1 - \\frac{..}{2bc}}{..}` with
    the inner parts at the outer's size; a `\\frac` there renders smaller."""
    assert S._fraction_command([_g(10.0, 9.96)], [_g(10.0, 9.96)],
                               [_g(0.0, 9.96)], 9.96, 1) == "dfrac"


def test_an_inner_fraction_at_script_size_stays_a_frac():
    assert S._fraction_command([_g(10.0, 7.0)], [_g(10.0, 7.0)],
                               [_g(0.0, 9.96)], 9.96, 1) == "frac"


def test_an_outermost_full_size_fraction_stays_a_frac():
    assert S._fraction_command([_g(10.0, 9.96)], [_g(10.0, 9.96)],
                               [_g(0.0, 9.96)], 9.96, 0) == "frac"


def test_an_inline_text_style_fraction_is_not_a_marker():
    """held-out lib:a9647f8e368f p267: `\\frac{f}{\\ell^{m}}` with 6.97 pt parts in
    a 9.96 pt line read `{}^{\\frac{f}{\\ell^{m}}}`: small glyphs above the
    baseline, taken for a footnote-style marker."""
    num = D.GlyphNode(id="n", page=1, rect=(130.5, 557.9, 134.4, 564.8), text="f", cid=0,
                      glyphname="f", fontname="ABC+CMMI7", family="math-italic", size=6.97,
                      tex=D.TexToken("f", "atom", None, "corpus"), matrix=(6.97, 0, 0, 6.97, 130.5, 559.6))
    den = D.GlyphNode(id="d", page=1, rect=(128.0, 550.0, 131.3, 557.0), text="x", cid=0,
                      glyphname="x", fontname="ABC+CMMI7", family="math-italic", size=6.97,
                      tex=D.TexToken("x", "atom", None, "corpus"), matrix=(6.97, 0, 0, 6.97, 128.0, 551.7))
    bar = D.RuleNode(id="r", page=1, rect=(127.9, 557.7, 137.8, 557.7), role="fraction")
    sp = D.Span(id="s", kind="math", rect=(127.9, 550.0, 137.8, 564.8), glyphs=[num, den],
                rules=[bar], line_size=9.96, line_size_plain=9.96)
    out = S.span_to_tex(sp)
    assert out is not None and not out.startswith("{}^"), out


def _acc_glyph(text, name, x0, x1, base, stream, kind="atom", latex=None):
    return D.GlyphNode(id="a%s" % stream, page=1, rect=(x0, base - 1.9, x1, base + 8.0), text=text, cid=0,
                       glyphname=name, fontname="ABC+CMMI10", family="math-italic", size=10.0,
                       tex=D.TexToken(latex if latex is not None else text, kind, None, "corpus"),
                       matrix=(10.0, 0, 0, 10.0, x0, base), stream=stream)


def test_a_narrow_accent_covers_the_glyph_after_it():
    """aflb472m968 p3: `x'(t)\\vec{i}` read `(t\\vec{)i}`, the arrow overlapping
    the `)` by 1.5 pt; a narrow accent covers one glyph, the next in the stream."""
    close = _acc_glyph(")", "parenright", 146.4, 150.2, 443.9, 1424)
    arrow = _acc_glyph("~", "vector", 148.7, 153.7, 446.2, 1425, kind="accent", latex=r"\vec")
    i = _acc_glyph("i", "i", 150.2, 153.7, 443.9, 1426)
    out = S._merge_accents([close, arrow, i])
    assert [g.tex.latex for g in out] == [")", r"\vec{i}"]


def _sz_glyph(text, x0, size, base, font="ABC+LatinModernMath-Regular", family="unicode-math"):
    return D.GlyphNode(id="p%s" % x0, page=1, rect=(x0, base - 0.2 * size, x0 + 0.5 * size, base + 0.7 * size),
                       text=text, cid=0, glyphname=None, fontname=font, family=family, size=size,
                       tex=D.TexToken(text, "atom", None, "corpus"), matrix=(size, 0, 0, size, x0, base))


def test_sentence_punctuation_on_the_baseline_is_not_a_script():
    """held-out Chats-5 p6: maths at 13.14 pt, prose at 10.91; the period
    ending `J_k = q^k.` was smaller than a base and the span deferred."""
    gl = [_sz_glyph("J", 100.0, 13.14, 83.65), _sz_glyph("k", 107.0, 9.2, 80.41),
          _sz_glyph("=", 113.0, 13.14, 83.65), _sz_glyph("q", 124.0, 13.14, 83.65),
          _sz_glyph("k", 131.0, 9.2, 88.42),
          _sz_glyph(".", 137.0, 10.91, 83.65, font="ABC+DejaVuSerif", family="text")]
    assert S.to_tex(gl, []) is not None


def _ti(text, x0, base=100.0, size=10.0, font="ABC+CMTI10", family="text-cm"):
    return D.GlyphNode(id="t%s" % x0, page=1, rect=(x0, base - 2, x0 + 4.0, base + 7), text=text, cid=0,
                       glyphname=text, fontname=font, family=family, size=size,
                       tex=D.TexToken(None, "unknown", None, "none"), matrix=(size, 0, 0, size, x0, base))


def test_two_cm_text_italic_letters_before_a_paren_are_a_word():
    """ldow2014_paper_03 p6: `Tok (E_{i,j})` in CMTI read as maths letters."""
    out = S._merge_function_names([_ti("T", 0.0), _ti("o", 4.0), _ti("k", 8.0), _ti("(", 14.0, font="ABC+CMR10")])
    assert out[0].tex.latex == r"\mathit{Tok}"


def test_a_word_does_not_run_across_baselines():
    """ldow p6's `T\\mathit{oTko}`: numerator and denominator letters
    interleave in x; a word's letters share a baseline."""
    gl = [_ti("T", 0.0), _ti("o", 4.0), _ti("T", 6.0, base=88.0), _ti("k", 8.0), _ti("o", 10.0, base=88.0),
          _ti("(", 14.0, font="ABC+CMR10")]
    out = S._merge_function_names(gl)
    assert not any("oT" in (g.tex.latex or "") for g in out)
