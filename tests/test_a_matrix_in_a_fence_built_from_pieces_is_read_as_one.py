r"""A matrix whose brackets CMEX builds from pieces reads as one matrix.

TeX's fixed sizes end at `\Bigg`; a taller bracket is built from a top, extension and bottom piece, and
`merge_fragments` folds the stack into one `\left(` named after its first piece. Only Symbol's stacks counted as a
tall pair, so the rows inside a CMEX stack stayed lines of their own and the display kept an empty fence:
2509.12823 p28's `\phi = (\hspace{5.62em})` above `1 -\tau 0 0`, `\tau 1 0 0`, `0 0 2 \epsilon`.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

texmap = pytest.importorskip("pdfreader.texmap")
dm = pytest.importorskip("pdfreader.docmodel_six")

# text, font, glyph name, size, rect, baseline, latex, kind -- 2509.12823 p28's first matrix, fences folded
_FENCE = [
    ("=", "CMR10", "equal", 10.91, (281.4, 516.8, 289.9, 527.7), 519.0, "=", "atom"),
    ("(", "CMEX10", "parenlefttp", 10.91, (292.9, 508.1, 302.5, 551.8), 514.7, r"\left(", "delimiter"),
    (")", "CMEX10", "parenrighttp", 10.91, (363.8, 508.1, 373.3, 551.8), 514.7, r"\right)", "delimiter"),
    (",", "CMMI10", "comma", 10.91, (375.1, 516.8, 378.1, 527.7), 518.9, ",", "atom"),
]
_ROWS = [
    [("1", "CMR10", "one", (302.7, 536.4, 308.2, 547.3), 538.5, "1"),
     ("−", "CMSY10", "minus", (318.4, 536.4, 326.9, 547.3), 538.5, "-"),
     ("τ", "CMMI10", "tau", (326.9, 536.4, 331.7, 547.3), 538.5, r"\tau"),
     ("0", "CMR10", "zero", (342.9, 536.4, 348.3, 547.3), 538.5, "0"),
     ("0", "CMR10", "zero", (358.3, 536.4, 363.8, 547.3), 538.5, "0")],
    [("τ", "CMMI10", "tau", (302.5, 523.4, 307.2, 534.4), 525.6, r"\tau"),
     ("1", "CMR10", "one", (322.9, 523.4, 328.4, 534.4), 525.6, "1"),
     ("0", "CMR10", "zero", (342.9, 523.4, 348.3, 534.4), 525.6, "0"),
     ("0", "CMR10", "zero", (358.3, 523.4, 363.8, 534.4), 525.6, "0")],
    [("0", "CMR10", "zero", (302.7, 510.5, 308.2, 521.4), 512.6, "0"),
     ("0", "CMR10", "zero", (322.9, 510.5, 328.4, 521.4), 512.6, "0"),
     ("2", "CMR10", "two", (342.9, 510.5, 348.3, 521.4), 512.6, "2"),
     ("ϵ", "CMMI10", "epsilon1", (358.8, 510.5, 363.2, 521.4), 512.6, r"\epsilon")],
]


def _g(k, t, font, name, size, rect, base, lat, kind):
    return dm.GlyphNode(id="g%d" % k, page=1, rect=rect, text=t, cid=0, glyphname=name, fontname="ABCDEF+" + font,
                        family="math", size=float(size), tex=texmap.TexToken(lat, kind, None, "corpus"),
                        matrix=(float(size), 0, 0, float(size), rect[0], base))


def _fence():
    return [_g(k, *r) for k, r in enumerate(_FENCE)]


def _rows():
    return [[_g(100 * (i + 1) + k, t, f, n, 10.91, r, b, lat, "atom") for k, (t, f, n, r, b, lat) in enumerate(row)]
            for i, row in enumerate(_ROWS)]


def test_a_folded_cmex_stack_is_a_tall_pair():
    spans = dm._delimited_spans(_fence(), 10.91)
    assert len(spans) == 1 and spans[0][3] - spans[0][2] > 40


def test_its_rows_join_the_fence():
    groups = [_fence()] + _rows()
    dm._absorb_delimited(groups, 10.91)
    assert len(groups[0]) == 4 + 13 and not any(groups[1:])


def test_the_matrix_is_built_in_its_own_fence():
    gs = _fence() + [g for r in _rows() for g in r]
    line = dm.LineNode(id="l", page=1, rect=(281.4, 508.1, 378.1, 551.8), type="text", glyphs=gs)
    tex = " ".join(dm.span_latex(s) or "" for s in line.spans if s.kind == "math")
    assert r"\left(\begin{" in tex and r"1 & -\tau & 0 & 0 \\ \tau & 1 & 0 & 0 \\ 0 & 0 & 2 & \epsilon" in tex, tex
    assert r"\right)" in tex, tex
