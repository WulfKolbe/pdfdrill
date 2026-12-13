r"""`\operatorname*{hocolim}_{\beta\in A}`: the author's operator, its limit centred under it.

No list holds such names, and letter by letter the limit was dealt out among
them (2103.01507 p151, `\mathrm{ho}_{\beta}\mathrm{c}_{\in}\mathrm{o}_{A}\mathrm{lim}`).
The glyphs are the pages' own, frozen.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import docmodel_six as dm
from pdfreader import structure as st
from pdfreader.texmap import TexToken

FIX = Path(__file__).parent / "fixtures" / "operators_with_a_limit_under.json"


def _glyphs(name):
    out = []
    for g in json.loads(FIX.read_text())[name]:
        g = {k: tuple(v) if isinstance(v, list) else v for k, v in g.items()}
        g["tex"] = TexToken(*g["tex"]) if g["tex"] is not None else None
        out.append(dm.GlyphNode(**g))
    return out


def _names(glyphs):
    return [g.tex.latex for g in dm._merge_operator_names(glyphs)
            if g.tex and (g.tex.latex or "").startswith("\\operatorname*")]


def test_a_name_with_a_limit_centred_under_it_is_one_operator():
    assert _names(_glyphs("hocolim")) == [r"\operatorname*{hocolim}"]


def test_a_limit_with_a_raised_part_is_still_one_row():
    """p57 `\\operatorname*{holim}_{Q\\in2^{p,q}}`"""
    assert _names(_glyphs("holim")) == [r"\operatorname*{holim}"]


def test_the_next_lines_superscript_is_no_limit():
    """1510.06699 p37: the `0` of `{}^{0}A` on the next line stands centred under "ned" in "defined"."""
    assert _names(_glyphs("defined")) == []


def test_a_name_with_nothing_under_it_stays_letters():
    gs = _glyphs("hocolim")
    base = max(g.baseline for g in gs if g.text == "h")
    assert _names([g for g in gs if abs(g.baseline - base) < 0.1]) == []


def test_a_subscript_beside_a_name_is_no_limit():
    gs = _glyphs("hocolim")
    row = [g for g in gs if g.text in "hocolim" and g.size > 8]
    sub = [g for g in gs if g.size < 8]
    dx = max(g.rect[2] for g in row) - min(g.rect[0] for g in sub)
    for g in sub:
        g.rect = (g.rect[0] + dx, g.rect[1], g.rect[2] + dx, g.rect[3])
    assert _names(gs) == []


def test_the_limit_is_set_under_it_and_its_overhang_is_not_a_space():
    r"""p150 `\equiv \operatorname*{hocolim}_{..}`: the limit begins 7.8 pt left of
    the name, and TeX sets that space itself; it was written `\equiv\hspace{0.57em}`."""
    gs = dm._merge_operator_names(_glyphs("equiv"))
    op = next(g for g in gs if g.tex.latex.startswith("\\operatorname*"))
    gs = [g for g in gs if g is op or g.tex.latex == r"\equiv"
          or (g.size < 8 and g.baseline < op.baseline - 3)]
    tex = st.to_tex(gs, [])
    assert tex.startswith(r"\equiv \operatorname*{hocolim}\limits_{f"), tex


def test_a_ligature_is_a_letter_of_its_upright_name():
    r"""2103.01507 p162 `\mathbb{S}^{\mathrm{mfib}}`, its `fi` one glyph, read `\mathrm{m}fi\mathrm{b}`."""
    row = sorted((g for g in _glyphs("hocolim") if g.size > 8 and g.text in "hocolim"),
                 key=lambda g: g.rect[0])[:3]
    for g, t in zip(row, ("m", "fi", "b")):
        g.text, g.tex = t, TexToken(t, "atom", None, "corpus")
    assert [g.tex.latex for g in st._merge_operator_runs(row)] == [r"\mathrm{mfib}"]


def test_an_exponent_that_ends_before_an_operator_is_not_its_limit():
    r"""0806.1585 p31 `e^{ik\varphi(y)} \det^{-1/2}`, read `e\qquad\det\limits^{ik\varphi(y)..}`."""
    tex = st.to_tex(_glyphs("exponent_before_det"), [])
    assert tex.startswith(r"e^{ik\varphi(y)} \det"), tex
