"""bbm's blackboard face is `\\mathbbm`, and the reading names the bbm package.

A dvips Type 3 font names its glyphs by their codes and carries no Unicode, so the code is the letter: bbm10's 49 is
the indicator `1`. Read as msbm10, whose 49 is a negated relation, the glyph had no LaTeX and its formula fell back
to flat text. amssymb draws no indicator, so the name stays and `needs` says which package it takes."""
from pdfreader import texmap
from pdfdrill import amsonly


def test_bbm_is_a_maths_family_of_its_own():
    assert texmap.family_of("ABCDEF+BBM10") == "bbm" == texmap.family_of("bbmss10")
    assert texmap.family_of("ABCDEF+BBOLD10") == "bbold"


def test_a_nameless_glyph_of_bbm_is_read_by_its_code():
    assert texmap.project("bbm", None, 49, "bbm10").latex == r"\mathbbm{1}"
    assert texmap.project("bbm", None, 82, "bbm10").latex == r"\mathbbm{R}"
    assert texmap.project("bbm", "one", 49, "bbm10").latex == r"\mathbbm{1}"


def test_the_reading_names_bbm_in_needs():
    d = {"pages": [{"page": 1, "lines": [{"id": "l0", "type": "text",
                                           "text": r"is at least $a(e)\mathbbm{1}_{(b > c)}$.",
                                           "text_display": r"is at least $a(e)\mathbbm{1}_{(b > c)}$."}]}]}
    amsonly.apply(d)
    assert d["needs"] == ["bbm"] and "stand_in" not in d["pages"][0]["lines"][0]
