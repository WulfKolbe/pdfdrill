"""A sign no table answers is written as the character the PDF gives it, where that is a real one."""
import pytest

from pdfreader import docmodel_six as dm
from pdfreader import structure as S
from pdfreader import texmap as T

MAIN, ITALIC = "CAAAAA+KaTeX_Main-Regular", "DAAAAA+KaTeX_Math-Italic"


def _g(t, x=100.0, base=500.0, size=10.0, name=None, font=MAIN, cid=23, width=5.0):
    fam = T.family_of(font.split("+")[-1])
    return dm.GlyphNode(id=f"{t}{x}{base}", page=1, rect=(x, base - 2, x + width, base + size - 2), text=t, cid=cid, glyphname=name,
                        fontname=font, family=fam, size=size, tex=T.project(fam, name, cid, font), matrix=(size, 0, 0, size, x, base),
                        stream=int(10 * x + base))


def test_a_browser_s_print_keeps_its_fraction():
    r"""lib:912a9f170ecc p1, `J = \frac{\mathrm{i}}{\hbar} z`: KaTeX's fonts arrive without glyph names"""
    row = [_g("J", 100, font=ITALIC), _g("=", 108, name="equal"), _g("i", 117, 507), _g("ℏ", 116, 491, width=7), _g("z", 125, font=ITALIC)]
    bar = dm.RuleNode(id="r", page=1, rect=(116, 503, 123, 503.5), role="fraction") if "role" in dm.RuleNode.__dataclass_fields__ else None
    out = S.to_tex(row, [bar])
    assert out is not None and r"\frac{\mathrm{i}}{\hbar}" in out and out.startswith("J =") and out.endswith("z")


@pytest.mark.parametrize("char, font, name, cid, want", [
    ("⟩", MAIN, None, 272, r"\rangle"), ("∣", MAIN, None, 204, "|"), ("∣", "A+NEWMATH-Regular", None, 204, r"\mid"),
    ("≫", "KXEHOS+CMSY10", None, 29, r"\gg"),             # lib:265db6b0a169 p110
    ("ℏ", MAIN, None, 156, r"\hbar")])
def test_the_character_s_command(char, font, name, cid, want):
    assert S._answered(_g(char, font=font, name=name, cid=cid)).tex.latex == want


@pytest.mark.parametrize("char, font, name, cid", [
    ("", MAIN, None, 12),                                # private use
    ("Ŵ", "A+RMTMI", "Gamma1", 12),                        # fncom-16-1078150 p3: the name says another sign
    ("≤", "A+SYMBOLX", None, 0x2264),                     # the bare code, no entry
    ("⎧", "A+KaTeX_Size4-Regular", None, 34),             # a piece of a brace
    ("√", MAIN, None, 40), ("^", MAIN, None, 65), ("�", MAIN, None, 3)])
def test_what_is_no_answer(char, font, name, cid):
    g = _g(char, font=font, name=name, cid=cid)
    assert S._by_character(g) is None


def test_mathtype_s_dots():
    assert T.project("text", "midhorizellipsis", 6, "HJNCIJ+MT-Extra").latex == r"\cdots"
