"""Every sign of the AMS and Computer Modern symbol fonts has the command LaTeX declares for it."""
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from pdfreader import texmap as T  # noqa: E402
from pdfreader.texsymbols import SYMBOLS  # noqa: E402


def _p(font, name):
    return T.project(T.family_of(font), name, -1, font)


@pytest.mark.parametrize("font,name,want", [
    ("ABCDEF+txmiaX", "equal", "="), ("ABCDEF+txmiaX", "plus", "+"), ("ABCDEF+MSBM10", "multicloseright", r"\rtimes"),
    ("ABCDEF+txsys", "nexists", r"\nexists"),
    ("ABCDEF+MSAM10", "squaremultiply", r"\boxtimes"), ("ABCDEF+CMSY10", "logicalnot", r"\neg"),
    ("ABCDEF+txsys", "logicalnot", r"\neg"), ("ABCDEF+CMSY10", "turnstileright", r"\dashv"),
    ("ABCDEF+CMSY10", "turnstileleft", r"\vdash"), ("ABCDEF+CMSY10", "diamond", r"\diamondsuit"),
    ("ABCDEF+MSAM10", "diamond", r"\lozenge"), ("ABCDEF+CMSY10", "diamondmath", r"\diamond")])
def test_the_sign_is_read(font, name, want):
    assert _p(font, name).latex == want


def test_an_accent_of_newtx_is_an_accent():
    assert _p("ABCDEF+txsys", "vec")[:2] == (r"\vec", "accent")
    assert _p("ABCDEF+txsys", "ddotacc")[:2] == (r"\ddot", "accent")


def test_a_bold_script_letter_is_bold():
    assert _p("ABCDEF+CMBSY10", "X").latex == r"\boldsymbol{\mathcal{X}}"
    assert _p("ABCDEF+CMSY10", "X").latex == r"\mathcal{X}"


def test_a_part_of_a_sign_is_no_sign():
    for name in ("negationslash", "circlecopyrt"):
        assert _p("ABCDEF+CMSY10", name).latex is None


@pytest.mark.skipif(shutil.which("kpsewhich") is None, reason="no TeX")
def test_the_table_is_what_the_generator_writes():
    import gen_texsymbols as G
    if not G.read("msam10.afm") or not G.read("txsyc.afm"):
        pytest.skip("the fonts' AFM files are not installed")
    assert G.tables() == SYMBOLS


def test_the_gap_after_a_script_letter_is_tex_own():
    assert T.italic_correction(r"\mathcal{T}") == 0.254
    assert T.italic_correction(r"\boldsymbol{\mathcal{T}}") == 0.254
    assert T.italic_correction(r"\boldsymbol{V}") == T.italic_correction("V")


def test_upright_greek_of_newtx_is_maths_and_the_bold_one_bold():
    r"""2505.21946 p8 `\Delta\boldsymbol{\Psi}_d = ..`."""
    assert T.family_of("A+LibertineMathRM") == T.family_of("A+LibertineMathBRM") == "unicode-math"
    assert T.unicode_latex("uni0394") == "\\Delta" and T.unicode_latex("u1D6BF") == "\\mathbf{\\Psi}"
    assert T.unicode_latex("u1D6A8") == "\\mathbf{A}"


@pytest.mark.parametrize("font,name,want", [
    ("A+RMTMI", "Gamma1", r"\Gamma"), ("A+MTMI3", "Delta1", r"\Delta"), ("A+txsyc", "nelement", r"\notin"),
    ("A+MSAM7", "check", r"\checkmark"), ("A+MSAM10", "rightanglenw", r"\ulcorner"), ("A+MSAM10", "rightanglene", r"\urcorner")])
def test_signs_of_the_board_sets_that_were_unread(font, name, want):
    assert _p(font, name).latex == want


def _glyph(font, name, text):
    from pdfreader import docmodel_six as dm, structure as st
    fam = T.family_of(font)
    g = dm.GlyphNode(id="g", page=1, rect=(0, 0, 5, 10), text=text, cid=200, glyphname=name, fontname=font, family=fam, size=10.0,
                     tex=T.project(fam, name, 200, font), matrix=(1, 0, 0, 1, 0, 2), stream=0)
    return st.to_tex([g])


@pytest.mark.parametrize("font,name,text,want", [
    ("A+MT2MIT", "one", "1", "1"),                                              # lib:2e7715ad935a p202
    ("A+LatinModernMath-Regular", None, "\u212c", r"\mathcal{B}"),              # Chats-5 p6
    ("A+LatinModernMath-Regular", None, "\u2236", ":"),
    ("A+CMSY10", None, "B", r"\mathcal{B}")])                                    # 0864 p4
def test_a_character_the_page_names_is_written(font, name, text, want):
    assert _glyph(font, name, text) == want


def _entered(char, name, font="A+CMMI12", cid=18):
    from pdfreader import docmodel_six as dm, structure as S, texmap as T
    fam = T.family_of(font)
    g = dm.GlyphNode(id="g", page=1, rect=(0, 0, 5, 9), text=char, cid=cid, glyphname=name, fontname=font, family=fam, size=10.0,
                     tex=T.project(fam, name, cid, font), matrix=(1, 0, 0, 1, 0, 0), stream=0)
    return S, g


def test_a_character_that_contradicts_the_name_is_named_once(capsys):
    """lib:8fb4c29480b2 p4 prints theta and enters omega; fncom-16-1078150 p3 prints Gamma and enters W with a circumflex."""
    S, g = _entered("ω", "theta")
    S.MISNAMED.clear()
    S.note_wrong_characters([g, g])
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "theta" in err and "CMMI12" in err and "U+03C9" in err and r"\theta" in err
    assert S.wrong_character(_entered("Ŵ", "Gamma1", "A+RMTMI", 61)[1]) == ("Ŵ", "Γ")


def test_what_is_no_wrong_character():
    for char, name, cid in (("k", "bardbl", 107), ("θ", "theta", 18), ("ü", "u", 117), ("∆", "Delta", 1), ("∥", "bardbl", 107)):
        S, g = _entered(char, name, cid=cid)
        assert S.wrong_character(g) is None, (char, name)


def test_the_gap_after_an_accented_letter_is_its_letters_own():
    r"""1907.01439 p6's `P(\hat{Y} = 1 ..)` was written `\hat{Y}\,= 1`"""
    assert T.italic_correction(r"\hat{Y}") == T.italic_correction("Y") == 0.222
    assert T.italic_correction(r"\bar{\tau}") == T.italic_correction(r"\tau")
    assert T.italic_correction(r"\widehat{\mathcal{T}}") == T.italic_correction(r"\hat{\tilde{\mathcal{T}}}") == 0.254
    assert T.italic_correction(r"\hat{xy}") == T.italic_correction(r"\mathbf{V}") == 0.0


@pytest.mark.parametrize("font, name, want", [
    ("DENKNL+Times-Bold", "two", r"\mathbf{2}"),          # held-out lib:14fad4621f70 p178's heading
    ("ABCDEF+NimbusRomNo9L-Medi", "seven", r"\mathbf{7}"),
    ("DENKNL+Times-Roman", "two", "2"),                   # a regular figure stays plain
    ("DENKNL+Times-Bold", "parenleft", "("),              # and a bold bracket is not a figure
])
def test_a_figure_of_a_bold_text_face_is_bold(font, name, want):
    assert _p(font, name).latex == want


@pytest.mark.parametrize("tex, want", [
    (r"\mathbf{0}.\mathbf{5}\mathbf{5}\mathbf{3}\mathbf{3}^{\ast}", r"\mathbf{0.5533}^{\ast}"),   # lib:4035298a0439 p6
    (r"{}^{\mathbf{6}\mathbf{0}}", r"{}^{\mathbf{60}}"),
    (r"\mathbf{1}\to\mathbf{2}", r"\mathbf{1}\to\mathbf{2}"),      # two numbers stay two
    (r"\mathbf{x}\mathbf{1}", r"\mathbf{x}\mathbf{1}"),            # a letter is no figure
])
def test_a_bold_number_is_one_mathbf(tex, want):
    dm = pytest.importorskip("pdfreader.docmodel_six")
    assert dm._bold_number(tex) == want


@pytest.mark.parametrize("name, want", [
    ("a1", r"\lhd"), ("a48", r"\mho"), ("a49", r"\Join"), ("a50", r"\Box"), ("a51", r"\Diamond"),
    ("a59", r"\leadsto"), ("a60", r"\sqsubset"), ("a61", r"\sqsupset")])
def test_every_latexsym_sign_is_read(name, want):
    """latexsym.sty's `\\DeclareMathSymbol`s at lasy's codes; held-out lib:14fad4621f70 p178's `\\Box` read U+FFFD"""
    assert T.project("text", name, 2, "DEODCE+LASY10").latex == want


def test_a_harman_script_capital_is_mathscr():
    """held-out lib:45f88c7592a6 p159 sets `\\mathscr{D}` in Harman-Script (MathPix: \\mathscr{D}); ours read `D`"""
    assert _p("ABCDEF+Harman-Script", "D").latex == r"\mathscr{D}"
