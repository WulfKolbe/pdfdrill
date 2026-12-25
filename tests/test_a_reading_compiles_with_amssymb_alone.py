"""A name only another package defines (mathrsfs's \\mathscr, mathabx's \\widecheck) is written as the amsmath/amssymb
name that stands in for it, and the reading says where: `stand_in` on the line, `stand_ins` counted at the top."""
from pdfdrill import amsonly


def _reading(*texts):
    return {"pages": [{"page": 1, "lines": [{"id": f"l{i}", "type": "math", "text": t, "text_display": t}
                                           for i, t in enumerate(texts)]}]}


def test_names_are_replaced_and_counted():
    d = _reading(r"\[ \mathscr{F}_{t} \subset \mathscr{G} \]", r"$\widecheck{u}(\xi)$", r"$x \leq y$")
    assert amsonly.apply(d) == 3
    l0, l1, l2 = d["pages"][0]["lines"]
    assert l0["text"] == r"\[ \mathcal{F}_{t} \subset \mathcal{G} \]" == l0["text_display"]
    assert l1["text"] == r"$\check{u}(\xi)$"
    assert l0["stand_in"] == [r"\mathscr"] and l1["stand_in"] == [r"\widecheck"]
    assert "stand_in" not in l2 and l2["text"] == r"$x \leq y$"
    assert d["stand_ins"] == {"\\mathscr\u2192\\mathcal": 2, "\\widecheck\u2192\\check": 1}


def test_a_longer_name_is_not_touched():
    d = _reading(r"$\mathscrx{A}$ \widecheckmark")
    assert amsonly.apply(d) == 0 and "stand_ins" not in d


def test_a_reading_without_them_is_left_as_it_is():
    d = _reading(r"$\mathcal{A}$")
    before = repr(d)
    assert amsonly.apply(d) == 0 and repr(d) == before
