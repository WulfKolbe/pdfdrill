r"""A line of script-size glyphs inside a formula's box is that formula's scripts (held-out lib:4333fb33b38b p51).

Word sets `V_{OC} \cong V_{OCSTC} + ..` and draws every subscript after the whole formula; the bands left
`OC OCSTC STCPV` a text line of its own, and the formula read `V \quad \cong V \qquad + ..`.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")
_N = [0]


def _g(ch, x0, w, size, base):
    _N[0] += 1
    return dm.GlyphNode(id="g%d" % _N[0], page=1, rect=(x0, base - 0.2 * size, x0 + w, base + 0.8 * size),
                        text=ch, cid=0, glyphname=None, fontname="ABCDEF+Times-Italic", family="text", size=size,
                        tex=texmap.UNKNOWN, matrix=(size, 0, 0, size, x0, base))


def _line(id, kind, gs):
    return dm.LineNode(id=id, page=1, rect=(min(g.rect[0] for g in gs), min(g.rect[1] for g in gs),
                                            max(g.rect[2] for g in gs), max(g.rect[3] for g in gs)),
                       type=kind, glyphs=gs)


class _Page:
    def __init__(self, lines):
        self.lines = lines


def _formula():
    return _line("f", "formula", [_g("V", 57.4, 6.1, 10.0, 412.5), _g("=", 75.9, 5.5, 10.0, 412.5),
                                  _g("V", 83.5, 6.1, 10.0, 412.5), _g("+", 113.4, 5.5, 10.0, 412.5),
                                  _g("d", 126.0, 5.0, 10.0, 405.0), _g("d", 126.0, 5.0, 10.0, 419.0)])


def test_the_scripts_go_behind_the_glyph_they_hang_on():
    f = _formula()
    scripts = _line("s", "text", [_g("O", 62.6, 5.1, 7.0, 410.5), _g("C", 67.6, 4.6, 7.0, 410.5),
                                  _g("S", 88.8, 3.5, 7.0, 410.5), _g("T", 92.3, 3.9, 7.0, 410.5)])
    page = _Page([f, scripts])
    dm._scripts_into_their_formula(page)
    assert page.lines == [f]
    assert "".join(g.text for g in f.glyphs) == "VOC=VST+dd"


def test_a_label_on_the_formulas_baseline_is_no_script():
    f = _formula()
    label = _line("s", "text", [_g("a", 64.0, 3.0, 7.0, 412.5), _g("b", 67.0, 3.0, 7.0, 412.5)])
    page = _Page([f, label])
    dm._scripts_into_their_formula(page)
    assert page.lines == [f, label] and len(f.glyphs) == 6
