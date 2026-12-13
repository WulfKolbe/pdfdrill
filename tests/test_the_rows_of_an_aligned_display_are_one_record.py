r"""The rows of one aligned display are one record (`docmodel_six.join_aligned_rows`).

eqlists T1 (author LaTeX of arXiv displays): 50 of ours' misses on 400 rows
were an author's `aligned`/`align*` read as one display record per row. Rows
under each other whose first relation signs stand under each other (within
0.06 of the row height), or a row with none that begins at or right of it,
are one record, as glyphdrill4 r9d writes scan displays. A row's number
stays its own record, typed `equation_number`: folded in as an align* `\tag`
it was measured worse on the page judge and on T1.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


def _rec(i, text, x, y, w, h, relx=None, typ="math", row=None):
    """a display row; its relation sign 30 px wide from `relx`; `row` its baseline, size, ink top and bottom (pt)"""
    return {"id": "p1l%d" % i, "type": typ, "text": text, "text_display": text,
            "region": {"top_left_x": x, "top_left_y": y, "width": w, "height": h},
            "_relx": None if relx is None else [relx, relx + 30.0], "_row": row}


def _join(*recs):
    return dm.join_aligned_rows({"pages": [{"lines": list(recs)}]})["pages"][0]["lines"]


def test_rows_aligned_at_their_relation_are_one_aligned_display():
    """arxiv.2106.07890 p19: `\\widehat{L}(h, f\\times g) = ...` and four rows `= ...` under its `=`."""
    out = _join(_rec(1, "\\[\nL(h) = a\n\\]", 300, 100, 400, 60, 420.0),
                _rec(2, "\\[\n= b\n\\]", 420, 170, 200, 60, 420.0),
                _rec(3, "\\[\n= c + d\n\\]", 421, 240, 300, 60, 421.0))
    assert len(out) == 1
    assert out[0]["text"] == "\\[\n\\begin{aligned}L(h) &= a \\\\ &= b \\\\ &= c + d\\end{aligned}\n\\]"
    assert out[0]["region"] == {"top_left_x": 300, "top_left_y": 100, "width": 421, "height": 200}
    assert "_relx" not in out[0]


def test_a_continuation_row_starts_at_the_relation():
    """arxiv.1602.04650 p6: `+ |E \\cap A| \\log(d_O)` under the `=` of the row above."""
    out = _join(_rec(1, "\\[\nL = a\n\\]", 300, 100, 400, 60, 420.0),
                _rec(2, "\\[\n+ b\n\\]", 440, 170, 200, 60, None))
    assert [r["text"] for r in out] == ["\\[\n\\begin{aligned}L &= a \\\\ &+ b\\end{aligned}\n\\]"]


def test_two_centred_displays_stay_two():
    """Each centred, their signs apart: two displays, not one."""
    out = _join(_rec(1, "\\[\na = b\n\\]", 400, 100, 200, 60, 470.0),
                _rec(2, "\\[\nxyz = w\n\\]", 380, 170, 240, 60, 450.0))
    assert len(out) == 2 and "aligned" not in out[0]["text"] + out[1]["text"]


def test_rows_with_text_between_them_stay_two():
    out = _join(_rec(1, "\\[\na = b\n\\]", 400, 100, 200, 60, 470.0),
                _rec(2, "and so", 100, 170, 800, 30, None, "text"),
                _rec(3, "\\[\nc = d\n\\]", 400, 210, 200, 60, 470.0))
    assert len(out) == 3


def test_a_number_beside_a_row_stays_its_own_record():
    """arxiv.1705.02669 p6: `(16)` came back as a text line between the second and third row."""
    out = _join(_rec(1, "\\[\n\\sigma = s\n\\]", 1183, 745, 140, 73, 1228.0),
                _rec(2, "\\[\n\\mu = m\n\\]", 1183, 831, 368, 68, 1228.0),
                _rec(3, "(16)", 1950, 850, 50, 30, None, "text"),
                _rec(4, "\\[\n= m + s\n\\]", 1228, 913, 332, 68, 1228.0))
    assert len(out) == 2
    assert out[0]["text"] == "\\[\n\\begin{aligned}\\sigma &= s \\\\ \\mu &= m \\\\ &= m + s\\end{aligned}\n\\]"
    assert out[0]["region"]["top_left_x"] + out[0]["region"]["width"] == 1560
    assert (out[1]["type"], out[1]["text"]) == ("equation_number", "(16)")


def test_a_row_with_a_display_beside_it_is_not_a_row_of_the_block():
    """lib:5ff8fa17ee85 p6 (2.25): two displays on one line under four aligned rows."""
    out = _join(_rec(1, "\\[\na = b\n\\]", 400, 100, 300, 40, 480.0),
                _rec(2, "\\[\nc = d\n\\]", 400, 150, 300, 40, 480.0),
                _rec(3, "\\[\ne = f\n\\]", 400, 200, 150, 40, 480.0),
                _rec(4, "\\[\ng = h\n\\]", 700, 200, 150, 40, 760.0))
    assert len(out) == 3
    assert out[0]["text"] == "\\[\n\\begin{aligned}a &= b \\\\ c &= d\\end{aligned}\n\\]"


def test_a_sentence_in_parentheses_is_not_a_number():
    out = _join(_rec(1, "\\[\na = b\n\\]", 400, 100, 200, 60, 470.0),
                _rec(2, "(say, in minutes)", 100, 170, 800, 30, None, "text"),
                _rec(3, "\\[\n= d\n\\]", 470, 210, 200, 60, 470.0))
    assert len(out) == 3


def test_a_continuation_under_what_follows_the_sign_aligns_behind_it():
    """lib:3fe71b4ef018 p328 (14.4.15): `A = -\\frac..` and `+ \\frac..` under the `-`, not under the `=`."""
    out = _join(_rec(1, "\\[\nA = -x\n\\]", 600, 100, 800, 60, 650.0),
                _rec(2, "\\[\n+ y\n\\]", 690, 170, 600, 60))
    assert out[0]["text"] == "\\[\n\\begin{aligned}A = & -x \\\\ &+ y\\end{aligned}\n\\]"


def _moments(pitch, body="a"):
    """lib:b5bb54d3f554 p163: `M_1 = ..` to `M_4 = ..` at 9 pt, ink 8.5 up and 4 down, 18.3 pt apart there."""
    return [_rec(n, "\\[\nM_%d = %s\n\\]" % (n, body), 400, 100 + 64 * n, 300, 44, 480.0,
                 row=[404.3 - pitch * n, 9.0, 412.8 - pitch * n, 400.3 - pitch * n]) for n in range(4)]


@pytest.mark.parametrize("pitch", [12.0, 16.5, 18.3])
def test_rows_join_at_whatever_pitch_the_page_sets_them(pitch):
    """The judge sets a plain `aligned` at the page's row pitch (inkdrill 88d0722)."""
    assert len(_join(*_moments(pitch))) == 1


def test_rows_with_a_substack_join_only_at_the_pitch_of_aligned():
    """Such a display the judge sets at TeX's pitch (`display_rows`)."""
    body = "\\sum_{\\substack{i}} a"
    assert len(_join(*_moments(18.3, body))) == 4
    assert len(_join(*_moments(16.5, body))) == 1


def test_a_sums_limits_take_the_room_tex_gives_them():
    """arxiv.1511.08771 p118: `\\sum\\limits_{i,j=1}^{6}` in a 10.9 pt row; a CMEX sum comes as `X`."""
    from types import SimpleNamespace as G

    def g(text, x0, y0, x1, y1, size, base, tex=""):
        return G(text=text, rect=(x0, y0, x1, y1), size=size, matrix=(1, 0, 0, 1, x0, base),
                 baseline=base, tex=G(latex=tex) if tex else None)
    glyphs = [g("C", 100, 330, 108, 338, 10.9, 331), g("=", 112, 332, 120, 336, 10.9, 331),
              g("X", 130, 320, 145, 345, 10.9, 331, "\\sum"), g("6", 135, 347, 139, 352, 7.6, 347),
              g("i", 133, 312, 136, 318, 7.6, 313), g("a", 150, 330, 156, 336, 10.9, 331)]
    ln = G(glyphs=glyphs, rect=(100, 312, 156, 352))
    base, size, top, bottom = dm._row_metrics(ln)
    assert (base, size) == (331, 10.9)
    assert top == pytest.approx(352 + 1.09) and bottom == pytest.approx(312 - 1.09)


def test_rows_whose_relation_stands_in_brackets_are_not_aligned():
    """lib:75d36b26d9b3 p11: `v_{2}(2 = row#(..))` over `v_{3}(3 = ..)`: no place for `&` at that `=`."""
    out = _join(_rec(1, "\\[\nv_{2}(2 = r)\n\\]", 300, 100, 400, 60, 420.0),
                _rec(2, "\\[\nv_{3}(3 = s)\n\\]", 300, 170, 400, 60, 420.0))
    assert len(out) == 2
