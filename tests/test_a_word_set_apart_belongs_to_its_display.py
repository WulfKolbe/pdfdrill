"""`v_i = f(c) \quad \text{for } i = 1`: the word and its gap are the display's (2505.04670 p5)"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfreader import docmodel_six as dm  # noqa: E402
from pdfreader import texmap as T  # noqa: E402


def _line(word, before, after, figure_font="CMR10"):
    x, gl = 10.0, []

    def put(t, font, name=None, w=5.0):
        nonlocal x
        fam = T.family_of(font)
        gl.append(dm.GlyphNode(id=f"g{len(gl)}", page=1, rect=(x, 98, x + w, 108), text=t, cid=ord(t), glyphname=name or t,
                               fontname="A+" + font, family=fam, size=10.0, tex=T.project(fam, name or t, ord(t), font),
                               matrix=(1, 0, 0, 1, x, 100), stream=len(gl), upright=True))
        x += w
    for t, font, name in (("v", "CMMI10", None), ("=", "CMR10", "equal"), ("c", "CMMI10", None)):
        put(t, font, name)
        x += 2
    x += before - 2
    for t in word:
        put(t, "LinLibertineT")
    x += after
    for t, font, name in (("i", "CMMI10", None), ("=", "CMR10", "equal"), ("1", figure_font, "one")):
        put(t, font, name)
        x += 2
    return dm.LineNode(id="l", page=1, rect=(10, 98, x, 108), type="formula", glyphs=gl, rules=[])


@pytest.mark.parametrize("word, before, after, whole", [
    ("for", 10.5, 2.5, True), ("if", 10.5, 10.5, True),
    ("for", 3.0, 2.5, False),                                  # running text
    ("thus", 10.5, 10.5, False)])                              # no word that joins two formulas
def test_the_word_and_its_gap(word, before, after, whole):
    from pdfreader.structure import to_tex
    spans = _line(word, before, after).spans
    assert ([s.kind for s in spans] == ["math"]) == whole
    if whole:
        assert rf"c\quad\text{{{word}}}" in to_tex(spans[0].glyphs, [])


def test_a_figure_of_the_text_face_is_no_word():
    assert [s.kind for s in _line("for", 10.5, 2.5, "LinLibertineT").spans][0] == "math"
    ln = _line("for", 10.5, 2.5, "LinLibertineT")
    maths = {id(g) for g in ln.glyphs if g.family != "text"}
    assert len(dm._words_set_apart(ln.glyphs, maths)) == 3
