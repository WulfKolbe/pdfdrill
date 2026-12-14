r"""
B12, 0864 p4: `\bar{f}_{spc}` with "spc" set in the page's TEXT face
(NimbusRomNo9L-Regu, Times). `\mathrm{spc}` sets Computer Modern whatever
the document's font is, and every one of them was flagged on ink while every
`\text{spc}` beside it passed. A run of upright letters from a non-CM text
face is `\text{...}`; from a CM text face it stays `\mathrm{...}`, which is
the same face. Judge (pin f78391d) 0864 p4: 0.0098 -> 0.0039.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

S = pytest.importorskip("pdfreader.structure")
D = pytest.importorskip("pdfreader.docmodel_six")
from pdfreader.texmap import UNKNOWN


def _run(word, fontname, family, size=5.98, x=100.0, base=637.4):
    out = []
    for ch in word:
        w = 0.45 * size
        out.append(D.GlyphNode(
            id="g%.1f" % x, page=2, rect=(x, base - 0.2 * size, x + w, base + 0.7 * size),
            text=ch, cid=0, glyphname=ch, fontname=fontname, family=family,
            size=size, tex=UNKNOWN, matrix=(size, 0, 0, size, x, base)))
        x += w
    return out


def test_a_times_subscript_word_is_text():
    (g,) = S._merge_operator_runs(_run("spc", "ABCDEF+NimbusRomNo9L-Regu", "text"))
    assert g.tex.latex == r"\text{spc}"


def test_a_computer_modern_word_stays_mathrm():
    (g,) = S._merge_operator_runs(_run("spc", "ABCDEF+CMR6", "text-cm"))
    assert g.tex.latex == r"\mathrm{spc}"


@pytest.fixture(autouse=True)
def running_text(monkeypatch):
    monkeypatch.setattr(S, "_RUNNING_TEXT", ["NimbusRomNo9L-Regu"])


TIMES, TT = "ABCDEF+NimbusRomNo9L-Regu", "ABCDEF+NimbusMonL-Regu"


def test_a_function_name_keeps_the_text_face():
    """arxiv.2404.02905 p4 `\\text{lookup}(Z, q)` in Times: four letters before a `(` were `\\mathrm` whatever their font"""
    out = S._merge_function_names(_run("lookup", TIMES, "text", 9.96) + _run("(", "X+CMR10", "text-cm", 9.96, x=127.2))
    assert out[0].tex.latex == r"\text{lookup}"
    out = S._merge_function_names(_run("lookup", "X+CMR10", "text-cm", 9.96) + _run("(", "X+CMR10", "text-cm", 9.96, x=127.2))
    assert out[0].tex.latex == r"\mathrm{lookup}"


@pytest.mark.parametrize("font,family,want", [("X+CMTT10", "text-cm", r"\mathtt{smd}"), (TT, "text", r"\texttt{smd}")])
def test_a_typewriter_word_is_typewriter(font, family, want):
    """arxiv.1701.07696 p25 (CMTT10) read `\\mathrm{smd}`; arxiv.2302.07348 p13 (NimbusMonL)"""
    (g,) = S._merge_operator_runs(_run("smd", font, family))
    assert g.tex.latex == want


def test_a_subscript_under_the_word_does_not_cut_it():
    """arxiv.2507.21892 p4: the `t` of `\\mathbf{a}_{t}^{\\text{think}}` stands under the word's first letter"""
    word, sub = _run("think", TIMES, "text", 6.97), _run("t", "X+CMMI7", "math-italic", 6.97, x=100.5, base=630.0)
    out = S._merge_operator_runs([word[0]] + sub + word[1:])
    assert [g.text for g in out] == ["think", "t"] and out[0].tex.latex == r"\text{think}"


def test_a_subscript_beside_a_letter_still_cuts():
    """`T_i r`: a script that begins where the letter ends belongs to it"""
    t, i, r = _run("T", TIMES, "text", 10.0), _run("i", "X+CMMI7", "math-italic", 5.0, x=104.5, base=634.0), _run("r", TIMES, "text", 10.0, x=106.9)
    assert [g.text for g in S._merge_operator_runs(t + i + r)] == ["T", "i", "r"]


def test_a_lone_letter_of_a_script_keeps_the_text_face():
    """arxiv.2404.02905 p4's `\\lambda_{\\text{P}}`; at full size it stays as it was"""
    base = _run("L", "X+CMSY10", "math-symbol", 9.96, x=90.0)
    out = S._merge_operator_runs(base + _run("P", TIMES, "text", 6.97))
    assert out[1].tex.latex == r"\text{P}"
    out = S._merge_operator_runs(base + _run("P", TIMES, "text", 9.96))
    assert out[1].tex is UNKNOWN


def test_the_c_readings_words_take_the_face_of_ours():
    """arxiv.2507.21892 p6's `R_{\\text{format}}`, arxiv.2302.07348 p13's `nneg`"""
    cd = pytest.importorskip("pdfdrill.cdisplay")
    c = r"R_{\mathrm{format}} \mathtt{nneg} \mathrm{KL} \mathrm{formed} \mathrm{sup}"
    ours = [r"\[ R_{\text{format}} \texttt{nneg} \mathrm{KL} \text{KL} \]", r"$\text{ is }\mathrm{sup}$ well-formed"]
    assert cd._word_faces(c, ours) == r"R_{\text{format}} \texttt{nneg} \mathrm{KL} \text{formed} \mathrm{sup}"
    assert cd._word_faces(c, []) == c


def test_a_letter_under_an_accent_keeps_it():
    """1001850 p219: `\\mathfrak{C}_{\\tilde{\\mathrm{L}}}` lost its tilde to the lone letter's rule"""
    from dataclasses import replace
    from pdfreader.texmap import TexToken
    (g,) = _run("L", TIMES, "text", 6.97)
    g = replace(g, tex=TexToken(r"\tilde{\mathrm{L}}", "atom", None, "corpus"))
    out = S._merge_operator_runs(_run("C", "X+CMSY10", "math-symbol", 9.96, x=90.0) + [g])
    assert out[1].tex.latex == r"\tilde{\mathrm{L}}"


def test_a_letter_in_another_font_than_the_running_text_is_no_text(monkeypatch):
    """lib:45f88c7592a6 p159's script face read `\\text{I}`; the font is compared, not its class"""
    base = _run("L", "X+CMSY10", "math-symbol", 9.96, x=90.0)
    out = S._merge_operator_runs(base + _run("I", "X+Harman-Script", "text", 6.97))
    assert out[1].tex is UNKNOWN
    paren = _run("(", "X+CMR10", "text-cm", 9.96, x=127.2)
    assert S._merge_function_names(_run("lookup", "X+GraphikNaturel-Regular", "text", 9.96) + paren)[0].tex.latex == r"\mathrm{lookup}"
    monkeypatch.setattr(S, "_RUNNING_TEXT", [""])
    assert S._merge_operator_runs(base + _run("P", TIMES, "text", 6.97))[1].tex is UNKNOWN


def test_the_running_text_is_the_documents():
    from types import SimpleNamespace as N
    S.reads([N(lines=[N(glyphs=_run("words", "X+Georgia", "text"))])])
    assert S._RUNNING_TEXT == ["Georgia"]
