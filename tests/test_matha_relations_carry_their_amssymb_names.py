"""mathabx's matha font holds two pairs of <= and >= (mathabx.dcl): slanted ones at "A4-"A7, which amssymb calls
\\leqslant and friends, and barred ones at "A8-"AB, which mathabx calls \\varleq but amssymb sets as plain \\leq.
A reading writes amssymb's names, so a page set with mathabx reads like any other page."""
import pytest

T = pytest.importorskip("pdfreader.texmap")


@pytest.mark.parametrize("cid,name", [(0xA4, r"\leqslant"), (0xA5, r"\geqslant"), (0xA6, r"\nleqslant"),
                                      (0xA7, r"\ngeqslant"), (0xA8, r"\leq"), (0xA9, r"\geq"),
                                      (0xAA, r"\nleq"), (0xAB, r"\ngeq")])
def test_a_matha_relation_is_written_by_its_amssymb_name(cid, name):
    tok = T.mathabx_token("ABCDEF+TeX-matha10", cid)
    assert tok is not None and tok.latex == name
