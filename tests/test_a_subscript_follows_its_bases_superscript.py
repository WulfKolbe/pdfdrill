r"""lib:bdac87f1694c p50 (held-out draw): `d^{ij}_{l\lambda,l\lambda}`.

TeX ships the base, its superscripts, then its subscripts: `d i j l \lambda ,
l \lambda`. Pass 733 places each script on the row of the glyph the stream
set just before it, which for the subscript is `j`, itself a script on a
band of its own; the subscripts stayed a line of their own under three of
(3.59)'s four rows. `_past_superscripts` steps back to `d`, and only for a
subscript that begins where the superscript run does.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


def _g(stream, x0, w=3.0, size=7.0):
    return SimpleNamespace(stream=stream, rect=(x0, 0.0, x0 + w, size),
                           size=size)


# rows: 10 the display row, 9 the band of superscripts, 11 of subscripts
_GLYPHS = {474: (_g(474, 210.0, 5.0, 10.0), 10),  # d
           475: (_g(475, 215.4), 9),              # i
           476: (_g(476, 218.0), 9),              # j
           477: (_g(477, 215.3), 11),             # l
           478: (_g(478, 218.0), 11),             # \lambda
           482: (_g(482, 232.0, 3.0, 10.0), 10)}  # (


def _setup(glyphs):
    idx = sorted((s, row) for s, (_, row) in glyphs.items())
    at = {s: g for s, (g, _) in glyphs.items()}
    return idx, at


def test_the_subscript_goes_past_the_superscripts_to_its_base():
    idx, at = _setup(_GLYPHS)
    k = [s for s, _ in idx].index(477) - 1          # `j`, before `l`
    j = dm._past_superscripts(k, idx, 11, {9, 11}, at, 9.96)
    assert idx[j] == (474, 10)                      # `d`


def test_a_script_not_under_the_run_keeps_its_stream_base():
    # a fraction's operand after some other script, 20 pt to its right
    glyphs = dict(_GLYPHS)
    glyphs[477] = (_g(477, 240.0), 11)
    idx, at = _setup(glyphs)
    k = [s for s, _ in idx].index(477) - 1
    assert dm._past_superscripts(k, idx, 11, {9, 11}, at, 9.96) == k


def test_a_base_on_a_row_is_not_stepped_past():
    idx, at = _setup(_GLYPHS)
    k = [s for s, _ in idx].index(477) - 1
    # row 9 is not a band of scripts: `j` is the base
    assert dm._past_superscripts(k, idx, 11, {11}, at, 9.96) == k


def test_a_run_the_size_of_its_base_is_no_superscript():
    # held-out lib:5eaca668d00e p12: two legend lines of one size; the second
    # is not the first one's superscript run
    glyphs = dict(_GLYPHS)
    glyphs[474] = (_g(474, 210.0, 5.0, 7.0), 10)
    idx, at = _setup(glyphs)
    k = [s for s, _ in idx].index(477) - 1
    assert dm._past_superscripts(k, idx, 11, {9, 11}, at, 9.96) == k
