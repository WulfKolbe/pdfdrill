r"""Three dots a thin space apart are `\cdots` or `\ldots`: as three signs TeX sets each dot as an operator, wider than
the print (1205.5935 p59's `a^{i_1} \wedge \cdots \wedge a^{i_r}`)."""
from pdfreader import texmap
from pdfreader.docmodel_six import GlyphNode
from pdfreader.structure import to_tex

SIZE = 10.0


def _row(*signs):
    """(font, glyph name, text, advance in em, gap before it in em), set from left to right"""
    out, x = [], 100.0
    for k, (font, name, text, width, gap) in enumerate(signs):
        x += gap * SIZE
        family = texmap.family_of(font)
        out.append(GlyphNode(id=f"g{k}", page=1, rect=(x, 98.0, x + width * SIZE, 107.0), text=text, cid=-1,
                             glyphname=name, fontname=font, family=family, size=SIZE,
                             tex=texmap.project(family, name, -1, font), matrix=(SIZE, 0, 0, SIZE, x, 100.0), stream=k))
        x += width * SIZE
    return out


def _cdot(gap):
    return ("ABCDEF+CMSY10", "periodcentered", "·", 0.278, gap)


def _dot(gap):
    return ("ABCDEF+CMMI10", "period", ".", 0.278, gap)


def _x(gap=0.0):
    return ("ABCDEF+CMMI10", "x", "x", 0.572, gap)


def test_three_centred_dots_are_cdots():
    assert to_tex(_row(_x(), _cdot(0.167), _cdot(0.167), _cdot(0.167), _x(0.167)), []).replace(" ", "") == r"x\cdotsx"


def test_three_low_dots_are_ldots():
    assert to_tex(_row(_x(), _dot(0.167), _dot(0.167), _dot(0.167), _x(0.167)), []).replace(" ", "") == r"x\ldotsx"


def test_a_product_stays_a_product():
    assert r"\cdots" not in to_tex(_row(_x(), _cdot(0.222), _x(0.222), _cdot(0.222), _x(0.222), _cdot(0.222), _x(0.222)), [])


def test_four_dots_and_dots_far_apart_stay():
    assert r"\cdots" not in to_tex(_row(_x(), *[_cdot(0.167)] * 4, _x(0.167)), [])
    assert r"\cdots" not in to_tex(_row(_x(), *[_cdot(0.6)] * 3, _x(0.6)), [])
