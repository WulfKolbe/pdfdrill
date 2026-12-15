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
            "_rels": [] if relx is None else [[x, x + 30.0] for x in (relx if isinstance(relx, tuple) else (relx,))], "_row": row}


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
    assert "_rels" not in out[0]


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


def test_rows_share_a_relation_that_is_not_the_first_of_each():
    """2306.13098 p12 aligns at the sign before the last part; 1511.00652 p31's second row stands under the second `=`"""
    out = _join(_rec(1, "\\[\nA = a\n\\]", 800, 100, 400, 60, 853.0),
                _rec(2, "\\[\nf(A = 1) = B = b\n\\]", 600, 170, 600, 60, (739.0, 853.0)),
                _rec(3, "\\[\n= c = d\n\\]", 853, 240, 600, 60, (853.0, 1000.0)))
    assert [r["text"] for r in out] == [
        "\\[\n\\begin{aligned}A &= a \\\\ f(A = 1) = B &= b \\\\ &= c = d\\end{aligned}\n\\]"]


def test_one_relation_is_shared_by_all_rows_or_they_are_not_one():
    """the second row stands under the first `=` of row one, the third under the second"""
    out = _join(_rec(1, "\\[\na = b = c\n\\]", 400, 100, 400, 60, (450.0, 600.0)),
                _rec(2, "\\[\n= d\n\\]", 450, 170, 200, 60, 450.0),
                _rec(3, "\\[\nx + y = d\n\\]", 500, 240, 200, 60, 600.0))
    assert len(out) == 2 and "&= b = c" in out[0]["text"] and "aligned" not in out[1]["text"]


def test_a_row_whose_signs_are_counted_otherwise_gives_its_first_only():
    out = _join(_rec(1, "\\[\na = b\n\\]", 400, 100, 400, 60, (450.0, 600.0)),
                _rec(2, "\\[\nx + y = d\n\\]", 500, 170, 200, 60, 600.0))
    assert len(out) == 2


def test_an_arrow_aligns_too():
    r"""2001.04170 p4: ten rules `Typical(s, p) \Rightarrow Plausible(s, p)`"""
    out = _join(_rec(1, "\\[\nP(s) \\Rightarrow Q\n\\]", 468, 100, 424, 30, 664.0),
                _rec(2, "\\[\nT \\Rightarrow Q\n\\]", 489, 148, 382, 30, 664.0))
    assert [r["text"] for r in out] == ["\\[\n\\begin{aligned}P(s) &\\Rightarrow Q \\\\ T &\\Rightarrow Q\\end{aligned}\n\\]"]


def test_rows_that_end_at_one_x_are_aligned_without_a_mark():
    """2107.14795 p23; two rows whose numbers end at the margin do not"""
    rows = [("a = b; c = d", 724, 677, (761.0, 978.0)), ("x = y", 985, 416, 1072.0), ("F(x) = z", 794, 607, 1037.0)]
    out = _join(*(_rec(i, "\\[\n%s\n\\]" % t, x, 100 + 55 * i, w, 40, r) for i, (t, x, w, r) in enumerate(rows)))
    assert [r["text"] for r in out] == [
        "\\[\n\\begin{aligned}a = b; c = d \\\\ x = y \\\\ F(x) = z\\end{aligned}\n\\]"]
    out = _join(*(_rec(i, "\\[\n%s\\tag{%d}\n\\]" % (t, i), x, 100 + 55 * i, w, 40, r) for i, (t, x, w, r) in enumerate(rows)))
    assert len(out) == 3


@pytest.mark.parametrize("columns, left", [(True, 1), (False, 2)])
def test_a_display_in_the_other_column_is_not_beside(columns, left):
    """2001.04170 p4: three rules on the left stand at the height of three rows on the right"""
    recs = [_rec(1, "\\[\na = b\n\\]", 400, 100, 300, 30, 500.0), _rec(2, "\\[\nx = d\n\\]", 400, 148, 300, 30, 500.0),
            _rec(3, "\\[\nc > q\n\\]", 1300, 100, 300, 30, 1400.0)]
    if columns:
        recs += [_rec(4, "", 200, 50, 750, 900, None, "column"), _rec(5, "", 1000, 50, 750, 900, None, "column")]
    out = _join(*recs)
    assert len([r for r in out if r["type"] == "math" and r["region"]["top_left_x"] == 400]) == left


def test_the_relations_of_a_row_are_not_those_of_its_limits():
    """1903.04829 p13: `.. = \\frac{\\sum_{k=0}^{n-1} ..}{..}`; the `=` of a limit beside the row's middle is smaller"""
    from types import SimpleNamespace as N
    row = [("a", 0, 10), ("=", 10, 10), ("k", 20, 7), ("=", 26, 7), ("(", 40, 10), ("=", 50, 10), (")", 60, 10), ("=", 70, 10)]
    ln = N(rect=(0, 0, 80, 10), glyphs=[N(baseline=2, text=t, size=z, rect=(x, 2, x + 5, 8), tex=N(latex=t)) for t, x, z in row])
    assert dm._row_rels(ln) == [[10, 15], [70, 75]]


def test_the_rows_of_a_table_end_at_one_x_and_are_none():
    """lib:4fe66a01e509 p335: `K \\times S^1      Z \\times Z_2` over `(S^2, (2, 1))    Z \\times Z_2`"""
    out = _join(_rec(1, "\\[\nK\\hspace{6.76em}Z \\times Z\n\\]", 500, 100, 900, 40),
                _rec(2, "\\[\n(S, (2, 1))\\quad Z \\times Z\n\\]", 300, 150, 1100, 40))
    assert len(out) == 2


ROW = [100.0, 10.0, 107.0, 98.0]            # 10 pt, at 3 px per point


def _page(*recs):
    return dm.join_aligned_rows({"pages": [{"px_per_pt": 3.0, "lines": list(recs)}]})["pages"][0]["lines"]


def _d(i, body, x, y, w, relx=None, typ="math"):
    return _rec(i, "$" + body + "$" if typ == "text" else "\\[\n" + body + "\n\\]", x, y, w, 30, relx, typ, ROW)


def test_a_block_the_c_route_joined_takes_the_rows_above_and_below_it():
    """2412.08415 p13: four rows, the middle two came as one `aligned`"""
    block = _rec(2, "\\[\n\\begin{aligned}b&=c\\leq d,\\\\e&\\leq f,\\end{aligned}\n\\]", 300, 140, 300, 70, (400.0, 500.0), row=ROW)
    out = _page(_d(1, "a = h", 280, 100, 300, 400.0), block, _d(3, "g \\leq k", 320, 220, 200, 400.0))
    assert [r["text"] for r in out] == [
        "\\[\n\\begin{aligned}a &= h \\\\ b&=c\\leq d,\\\\e&\\leq f, \\\\ g &\\leq k\\end{aligned}\n\\]"]


def test_a_row_that_begins_with_an_operator_goes_on():
    """2004.13117 p3: `:= \\exists c :` and the rows `\\wedge ..` under it, one of them typed text"""
    out = _page(_d(1, "C := x :", 200, 100, 300, 300.0), _d(2, "s > 1", 292, 140, 100, 350.0),
                _d(3, "\\wedge c \\neq d", 299, 180, 100, None, "text"))
    assert [r["text"] for r in out] == ["\\[\n\\begin{aligned}C &:= x : \\\\ &s > 1 \\\\ &\\wedge c \\neq d\\end{aligned}\n\\]"]


def test_a_row_after_an_open_end_keeps_its_place():
    out = _page(_d(1, "L(a, b) =", 200, 100, 300, 470.0), _d(2, "x + y", 260, 140, 300))
    assert [r["text"] for r in out] == ["\\[\n\\begin{aligned}&L(a, b) = \\\\ &\\hspace{2.00em}x + y\\end{aligned}\n\\]"]


def test_centred_rows_as_close_as_gather_sets_them_are_one():
    """1904.10887 p3; two displays of their own stand further apart"""
    a, b = (1, "R = avg(U)", 300, 100, 200, 350.0), (2, "O = F(R, S, T)", 250, 145, 300, 290.0)
    assert [r["text"] for r in _page(_d(*a), _d(*b))] == ["\\[\n\\begin{gathered}R = avg(U) \\\\ O = F(R, S, T)\\end{gathered}\n\\]"]
    assert len(_page(_d(*a), _d(2, "O = F(R, S, T)", 250, 157, 300, 290.0))) == 2


def test_the_items_of_a_list_are_no_centred_rows():
    out = _page(_d(1, "\\mathrm{a})\\ x = y", 300, 100, 200, 350.0), _d(2, "\\mathrm{b})\\ y = x", 298, 145, 204, 360.0))
    assert len(out) == 2


def test_a_row_that_begins_left_of_the_block_gives_it_the_space():
    r"""sdisoth2013 p6: `\Longleftrightarrow ..` starts 2.4 em left of the first row; outside its box it was cut off"""
    out = _page(_d(1, "A = B", 300, 100, 300, 400.0), _d(2, "\\Longleftrightarrow C = D", 240, 140, 300, (240.0, 450.0)))
    assert [r["text"] for r in out] == [
        "\\[\n\\begin{aligned}\\hspace{2.00em}&A = B \\\\ &\\hspace{-2.28em}\\Longleftrightarrow C = D\\end{aligned}\n\\]"]


def test_a_number_at_the_left_is_a_record_of_its_own():
    """the same display's third row, `(9) <=> ..`, joins the others then"""
    row = _d(3, "(9)\\hspace{1.66em}\\Longleftrightarrow E = F", 100, 180, 440, (240.0, 460.0))
    row["_after"] = 240.0
    out = _page(_d(1, "A = B", 300, 100, 300, 400.0), _d(2, "\\Longleftrightarrow C = D", 240, 140, 300, (240.0, 450.0)), row)
    assert [(r["type"], r["region"]["top_left_x"]) for r in out] == [("math", 240), ("equation_number", 100)]
    assert out[1]["text"] == "(9)" and out[1]["region"]["width"] < 60
    assert out[0]["text"].count("\\Longleftrightarrow") == 2 and "(9)" not in out[0]["text"]


def test_rows_that_begin_at_one_x_are_one_block():
    """2602.14075 p7: `L(..) \\approx ..` over `d(L, L) \\leq ..`, their signs apart, their widths too"""
    out = _page(_d(1, "L(a) \\approx b", 300, 100, 500, 450.0), _d(2, "d(L, M) \\leq c", 301, 145, 300, 520.0))
    assert [r["text"] for r in out] == ["\\[\n\\begin{aligned}&L(a) \\approx b \\\\ &d(L, M) \\leq c\\end{aligned}\n\\]"]


def test_a_chance_relation_gives_way_to_the_left_edge():
    """DKT05 p4: rows 1 and 2 have their `=` under each other, rows 3 to 5 do not; 2404.02905 p9 in pairs"""
    out = _page(_d(1, "a = b", 300, 100, 300, 400.0), _d(2, "c = d", 300, 140, 400, 400.0),
                _d(3, "ef = g", 300, 180, 500, 430.0), _d(4, "hi = j", 301, 220, 350, 431.0))
    assert [r["text"] for r in out] == ["\\[\n\\begin{aligned}&a = b \\\\ &c = d \\\\ &ef = g \\\\ &hi = j\\end{aligned}\n\\]"]


def test_displays_of_their_own_at_one_x_stay_apart():
    a = _d(1, "a = b", 300, 100, 300, 400.0)
    assert len(_page(a, _d(2, "ef = g", 300, 175, 500, 430.0))) == 2                # the white of two displays
    assert len(_page(_d(1, "\\mathrm{a})\\ x = y", 300, 100, 200, 350.0), _d(2, "\\mathrm{b})\\ yy = x", 300, 140, 280, 390.0))) == 2


def test_the_points_of_a_list_and_unread_rows_stay_apart():
    """lib:fe3928259845 p4's `\\bullet p_1 + .. = 1`; a row that is not complete stays alone"""
    assert len(_page(_d(1, "\\bullet\;a = b", 300, 100, 200, 350.0), _d(2, "\\bullet\;ef = g", 300, 140, 280, 390.0))) == 2
    a, b = _d(1, "a = b", 300, 100, 200, 350.0), _d(2, "ef = g", 300, 140, 280, 390.0)
    b["complete"] = False
    assert len(_page(a, b)) == 2


def test_fragments_at_one_x_stay_apart():
    """1408.0838 p9: `\\theta` over `y`, the limits of an operator"""
    assert len(_page(_d(1, "\\theta", 300, 100, 20), _d(2, "y", 300, 135, 20))) == 2


def test_an_open_row_with_a_number_goes_on_below_it():
    """2103.01507 p33: `.. \\simeq (2.2.11)` over `\\operatorname{Map} ..`; not `y = (5)` at half height of its two cases
    (2606.17642 p4), whose second row begins beside it"""
    assert len(_page(_d(1, "ab \\simeq\\tag{5}", 440, 1692, 557, 970.0), _d(2, "M (S)", 965, 1746, 600))) == 1
    assert len(_page(_d(1, "y =\\tag{5}", 273, 1791, 80, 320.0), _d(2, "R (x)", 360, 1818, 500))) == 2


def test_rows_with_an_arrow_are_rows():
    """2103.01507 p127: `g_1 \\mapsto ..` over `g_2 \\mapsto ..`"""
    assert len(_page(_d(1, "a \\mapsto b", 300, 100, 200, None), _d(2, "c \\mapsto d", 300, 140, 200, None))) == 1


def test_a_row_without_its_gap_takes_the_measured_one():
    r"""arxiv.0210081 p11: our first row measured its gaps, the C route's second none; the page sets both `=` at one
    x, and without the gap the judge found the second 0.62 em to the left"""
    from pdfreader.docmodel_six import _row_gaps
    rows = _row_gaps([r"p_{-2}\hspace{0.63em}&=\hspace{0.64em}p_{-1} = 0",
                      r"\forall k\geq0: \qquad p_{k+1}&=\frac{a}{b},\\\psi(e)&=c",
                      r"&-\hspace{0.69em}32"])
    assert rows[1] == r"\forall k\geq0: \qquad p_{k+1}\hspace{0.63em}&=\frac{a}{b},\\\psi(e)\hspace{0.63em}&=c"
    assert rows[2] == r"&-\hspace{0.69em}32"            # nothing left of its `&`: the column is the other rows'


def test_a_gap_before_the_relation_only_is_no_column_gap():
    r"""held-out lib:5ff8fa17ee85 p6: one row with a gap before `=` alone, beside rows with none"""
    from pdfreader.docmodel_six import _row_gaps
    rows = [r"\mathbf{I}\hspace{0.62em}&= x", r"y &= z"]
    assert _row_gaps(rows) == rows
