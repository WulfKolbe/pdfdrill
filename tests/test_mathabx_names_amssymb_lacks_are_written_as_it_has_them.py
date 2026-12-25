"""A mathabx sign whose name amsmath + amssymb do not define, but which they can write exactly, is written so:
mathb's \\coloneq and \\eqcolon as := and =:, matha's \\divides and \\notdivides as \\mid and \\nmid, mathb's \\dotseq as
\\doteqdot, and the double brackets as [\\![ and ]\\!]. A reading then compiles with the two packages alone."""
import pytest

T = pytest.importorskip("pdfreader.texmap")


@pytest.mark.parametrize("font,name,want", [("mathb", "coloneq", ":="), ("mathb", "eqcolon", "=:"),
                                            ("matha", "divides", r"\mid"), ("matha", "notdivides", r"\nmid"),
                                            ("mathb", "dotseq", r"\doteqdot"), ("matha", "ldbrack", r"[\!["),
                                            ("matha", "rdbrack", r"]\!]")])
def test_the_sign_is_written_by_what_amssymb_defines(font, name, want):
    cid = next(c for c, n in T.MATHABX[font].items() if n == name)
    tok = T.mathabx_token(f"ABCDEF+TeX-{font}10", cid)
    assert tok is not None and tok.latex == want and tok.package is None
