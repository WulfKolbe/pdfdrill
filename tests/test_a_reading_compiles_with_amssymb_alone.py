"""A name only another package defines is written as the amsmath/amssymb name that stands in for it (mathabx's
\\widecheck as \\check), and the reading says where: `stand_in` on the line, `stand_ins` counted at the top. A name kept
with its package (mathrsfs's \\mathscr) stays, and the reading names the package in `needs`."""
from pdfdrill import amsonly


def _reading(*texts):
    return {"pages": [{"page": 1, "lines": [{"id": f"l{i}", "type": "math", "text": t, "text_display": t}
                                           for i, t in enumerate(texts)]}]}


def test_a_stand_in_is_written_and_counted():
    d = _reading(r"$\widecheck{u}(\xi) + \widecheck{v}$", r"$x \leq y$")
    assert amsonly.apply(d) == 2
    l0, l1 = d["pages"][0]["lines"]
    assert l0["text"] == r"$\check{u}(\xi) + \check{v}$" == l0["text_display"]
    assert l0["stand_in"] == [r"\widecheck"] and "stand_in" not in l1
    assert d["stand_ins"] == {"\\widecheck\u2192\\check": 2} and "needs" not in d


def test_script_letters_stay_and_name_their_package():
    d = _reading(r"\[ \mathscr{F}_{t} \subset \mathscr{G} \]", r"$\widecheck{u}$")
    amsonly.apply(d)
    l0, l1 = d["pages"][0]["lines"]
    assert l0["text"] == r"\[ \mathscr{F}_{t} \subset \mathscr{G} \]" and "stand_in" not in l0
    assert l1["text"] == r"$\check{u}$"
    assert d["needs"] == ["mathrsfs"] and d["stand_ins"] == {"\\widecheck\u2192\\check": 1}


def test_a_longer_name_is_not_touched():
    d = _reading(r"$\mathscrx{A}$ \widecheckmark")
    assert amsonly.apply(d) == 0 and "stand_ins" not in d and "needs" not in d


def test_a_reading_without_them_is_left_as_it_is():
    d = _reading(r"$\mathcal{A}$")
    before = repr(d)
    assert amsonly.apply(d) == 0 and repr(d) == before
