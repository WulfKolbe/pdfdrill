"""T-0181 (rule 6, coordinator's go): a display our line pass splits across
its fences is read by the C route, when its pinned binaries are declared.
born-0058 (1609.05293 p10): `\\[ Card(Q_i) := \\Biggl\\{ \\]` and two case rows
beside it became the C route's one `\\begin{cases}` line."""
import pytest

C = pytest.importorskip("pdfdrill.cdisplay")


def _ln(i, text, x, y, w=300, h=30, typ="math"):
    return {"id": "l%d" % i, "type": typ, "text": text, "text_display": text,
            "region": {"top_left_x": x, "top_left_y": y, "width": w, "height": h}}


CASES = [_ln(1, r"\[ Card(Q_{i}) := \Biggl\{ \]", 700, 1841, 320, 40),
         _ln(2, r"$Card(Q_{1})$ if $i = 1$", 1040, 1851, 300, 30),
         _ln(3, r"$\prod Card(Q_{j}) \cdot Sel(C_{j})$ if $i > 1$", 1040, 1891, 380, 40)]


def test_fences_are_counted_by_their_spelling():
    assert C.fence_balance(r"\[ Card(Q_{i} ) := \Biggl\{ \]") == 1
    assert C.fence_balance(r"$Card(Q_{1} )$") == 0
    assert C.fence_balance(r"\{x\}") == 0
    assert C.fence_balance(r"\left( a \right] ") == 0


def test_a_cases_block_is_one_group_with_its_rows_beside_the_brace():
    assert C.split_groups(CASES) == [[0, 1, 2]]


def test_a_display_on_one_line_is_no_group():
    assert C.split_groups([_ln(1, r"\[ \left( a \right) \]", 100, 100)]) == []


def test_nothing_changes_without_the_binaries(monkeypatch):
    monkeypatch.delenv("PDFDRILL_C_ROUTE", raising=False)
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in CASES]}]}
    out, n, note = C.splice("x.pdf", data)
    assert n == 0 and note == "" and out["pages"][0]["lines"] == CASES


def test_the_c_routes_whole_display_replaces_the_group(monkeypatch):
    # the C route's own reading of born-0058's display (pdf2mmd3 3caba68
    # `pdfread` + gd3 40832f4 `blob2tex`, cdisplay._c_page on 1609.05293 p10)
    whole = {"type": "math", "text": "\\[\nCard(Q_{i}):=\\begin{cases}Card(Q_{1})&\\text{if }i=1\\\\"
                                     "\\prod\\nolimits_{j=1}^{i-1}Card(Q_{j})\\cdot\\mathit{Sel}(C_{j})"
                                     "&\\text{if }i>1\\end{cases}\n\\]",
             "region": {"top_left_x": 721, "top_left_y": 1841, "width": 690, "height": 93}}
    piece = {"type": "math", "text": r"\[ \mathrm{if}i=1 \]",
             "region": {"top_left_x": 1313, "top_left_y": 1852, "width": 98, "height": 22}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [whole, piece])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in CASES]}]}
    out, n, _ = C.splice("x.pdf", data)
    lines = out["pages"][0]["lines"]
    assert n == 1 and len(lines) == 1
    assert lines[0]["text"] == whole["text"]
    assert lines[0]["drill"]["source"].startswith("c-route ")
    assert lines[0]["drill"]["replaced"] == ["l1", "l2", "l3"]


def test_rows_of_one_array_read_row_by_row_take_the_c_routes_matrix(monkeypatch):
    # born-0107 (1808.07302 p17): each row of ours balances its own fences
    rows = [_ln(1, r"$(0$ 1 0 0 $1) \left(1\right)$", 726, 872, 405, 40),
            _ln(2, r"0 1 0 0 1 $= 1 \bigl(0$ 1 0 0 $1\bigr) .$", 757, 913, 657, 41),
            _ln(3, "0 0 0 0 0 0", 757, 964, 345, 24, typ="text")]
    whole = {"type": "math", "text": r"\[ \begin{pmatrix}0&1\\0&1\end{pmatrix}=x \]",
             "region": {"top_left_x": 720, "top_left_y": 860, "width": 700, "height": 130}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [whole])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in rows]}]}
    out, n, _ = C.splice("x.pdf", data)
    assert n == 1 and [l["text"] for l in out["pages"][0]["lines"]] == [whole["text"]]


def test_a_display_ours_read_as_two_rows_takes_the_c_reading(monkeypatch):
    """T-0181 arm (a), measured on state 149's sets (board unchanged, held-out
    8 better, 1 worse from a C parser fault): a C display over two or more
    rows of ours is taken, fences balanced or not. (Before, an `aligned` over
    balanced rows was refused: the born-0034/0113 losses of the old C pair.)"""
    rows = [_ln(1, r"$Z_{t} = 0.9Z_{t-1}$", 700, 100, 300, 30),
            _ln(2, r"$X_{tk} = \arctan(Z_{t}/k)$", 700, 140, 300, 30)]
    # A hand-written stand-in (25a48b75), not a page's reading: its C text
    # carries the two `=` its own rows hold, as any reading of them would.
    c = {"type": "math", "text": r"\[ \begin{aligned}Z_{t}&=0.9Z_{t-1}\\X_{tk}&=\arctan(Z_{t}/k)\end{aligned} \]",
         "region": {"top_left_x": 690, "top_left_y": 95, "width": 320, "height": 80}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in rows]}]}
    assert C.splice("x.pdf", data)[1] == 1


def test_a_display_ours_read_flat_takes_the_c_reading(monkeypatch):
    """held-out lib:8fb4c29480b2 p4: `\\theta\\ast n+12` for
    `\\theta^{\\ast n+\\frac{1}{2}}`."""
    flat = [_ln(1, r"\[ \theta\ast n+12 = \theta n \]", 700, 100, 300, 30)]
    c = {"type": "math", "text": r"\[ \theta^{\ast n+\frac{1}{2}}=\theta^{n} \]",
         "region": {"top_left_x": 690, "top_left_y": 95, "width": 320, "height": 40}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in flat]}]}
    out, n, _ = C.splice("x.pdf", data)
    assert n == 1 and out["pages"][0]["lines"][0]["text"] == c["text"]


def test_a_display_ours_read_with_structure_stays_ours(monkeypatch):
    mine = [_ln(1, r"\[ \theta^{n+1} = \frac{a}{b} \]", 700, 100, 300, 30)]
    c = {"type": "math", "text": r"\[ \theta^{n+1}=\frac{a}{b} \]",
         "region": {"top_left_x": 690, "top_left_y": 95, "width": 320, "height": 40}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in mine]}]}
    assert C.splice("x.pdf", data)[1] == 0


def test_a_c_display_over_half_of_our_line_does_not_take_it(monkeypatch):
    """held-out lib:5ff8fa17ee85 p6: our line holds two formulas side by side;
    the C route read them as two displays, and the one covering the right
    half took the whole line, losing the left formula (17 page glyphs). A
    line of ours that two C lines share is neither's; nor is it a row of
    displays, since they are not punctuated as a list."""
    # read flat, so a trigger fires; only the coverage keeps the line ours
    ours = [_ln(1, r"\[ 3Io = eoI , -3I\infty = eoI \]", 293, 903, 901, 37)]
    right = {"type": "math", "text": r"\[ -3I_{\infty}=e_{o}I \]",
             "region": {"top_left_x": 676, "top_left_y": 903, "width": 518, "height": 35}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    left = {"type": "math", "text": r"\[ 3I_{o}=e_{o}I \]",
            "region": {"top_left_x": 293, "top_left_y": 903, "width": 330, "height": 35}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [left, right])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in ours]}]}
    out, n, _ = C.splice("x.pdf", data)
    assert n == 0 and out["pages"][0]["lines"][0]["text"] == ours[0]["text"]


def test_a_row_of_c_displays_replaces_the_one_line_of_ours(monkeypatch):
    """held-out lib:2e7715ad935a p202: ours one line `Fs \mapstochar\rightarrow
    F\alpha s-1, vsk ..`, the C route two displays on its row. A C line that
    reads less than half our line's symbols does not take it."""
    ours = [_ln(1, r"\[ Fs \mapstochar\rightarrow F\alpha s-1, vsk \mapstochar\rightarrow v\alpha ks+-11. \]",
                716, 1766, 446, 43)]
    ours[0]["font_size"] = 35
    a = {"type": "math", "text": r"\[ F_{s}\mapsto F_{\alpha s-1}, \]",
         "region": {"top_left_x": 716, "top_left_y": 1776, "width": 188, "height": 29}}
    b = {"type": "math", "text": r"\[ v_{s}^{k}\mapsto v_{\alpha s-1}^{k+1}. \]",
         "region": {"top_left_x": 979, "top_left_y": 1766, "width": 182, "height": 44}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [b, a])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in ours]}]}
    out, n, _ = C.splice("x.pdf", data)
    lines = out["pages"][0]["lines"]
    # ...as ONE display: MathPix's record is `F_{s} \\mapsto .., \\quad v_{s}^{k} \\mapsto ..`, the author's too
    assert n == 1 and [l["text"] for l in lines] == [
        "\\[\nF_{s}\\mapsto F_{\\alpha s-1}, \\qquad v_{s}^{k}\\mapsto v_{\\alpha s-1}^{k+1}.\n\\]"]
    assert lines[0]["drill"]["replaced"] == ["l1"]
    assert lines[0]["region"] == {"top_left_x": 716, "top_left_y": 1766, "width": 445, "height": 44}
    # a C reading that carries too little of the line takes nothing
    thin = dict(b, text=r"\[ - \]")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [thin, dict(a, text=r"\[ - \]")])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in ours]}]}
    assert C.splice("x.pdf", data)[1] == 0


def test_a_c_reading_that_drops_the_display_is_not_taken(monkeypatch):
    """held-out Chats-5 p6: ours split the display into its `\\infty` row and
    the rest; the C route read the box as `-`, and taking it lost the
    formula."""
    rows = [_ln(1, r"\[ \infty \]", 300, 790, 40, 20),
            _ln(2, r"\[ \sum_{n=1}(-1)^{n} \ln (1 + \frac{1}{n} ) . \]", 300, 812, 400, 40)]
    c = {"type": "math", "text": r"\[ - \]",
         "region": {"top_left_x": 290, "top_left_y": 785, "width": 420, "height": 70}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in rows]}]}
    assert C.splice("x.pdf", data)[1] == 0


def test_brackets_ours_left_unsized_around_a_fraction_take_the_c_reading(monkeypatch):
    """held-out Chats-5 p6 / 0111016 p7: ours `\\ln (1 + \\frac{1}{n} )`, the C
    route `\\ln\\left(1+\\frac{1}{n}\\right)`."""
    mine = [_ln(1, r"\[ \sum_{n=1}^{\infty} \ln (1 + \frac{1}{n} ) . \]", 700, 100, 300, 40)]
    c = {"type": "math", "text": r"\[ \sum_{n=1}^{\infty}\ln\left(1+\frac{1}{n}\right). \]",
         "region": {"top_left_x": 690, "top_left_y": 95, "width": 320, "height": 50}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in mine]}]}
    assert C.splice("x.pdf", data)[1] == 1


def test_a_fraction_ours_read_flat_takes_the_c_reading(monkeypatch):
    """held-out sigma26-090 p28: ours `-\\pi4 \\sqrt2\\tau ip`, the C route
    `-\\frac{4}{\\pi}\\sqrt{\\frac{2ip}{\\tau}}` (trigger 5: more fractions)."""
    mine = [_ln(1, r"\[ ZG(\tau) = -\pi4 \sqrt{2\tau} ip \int_{0}^{\infty} du \]", 700, 100, 400, 40)]
    c = {"type": "math", "text": r"\[ ZG(\tau)=-\frac{4}{\pi}\sqrt{\frac{2ip}{\tau}}\int_{0}^{\infty}du \]",
         "region": {"top_left_x": 690, "top_left_y": 95, "width": 420, "height": 50}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in mine]}]}
    assert C.splice("x.pdf", data)[1] == 1


def test_a_c_line_held_by_a_line_of_ours_it_does_not_replace_is_not_taken(monkeypatch):
    """held-out lib:a30b60dd1ebb p16: the C display replaced a stray fragment
    of ours and kept our line over the whole row, setting the formula twice."""
    row = _ln(1, r"\[ u_{A}^{A} = x , u_{A'}^{A} u_{A}^{B} = |x|^{2} I \]", 241, 626, 1041, 40)
    frag = _ln(2, r"\[ B' \]", 400, 620, 20, 15)
    c = {"type": "math", "text": r"\[ u_{A'}^{A}u_{A}^{B'}=|x|^{2}I_{A'}^{B'} \]",
         "region": {"top_left_x": 241, "top_left_y": 618, "width": 314, "height": 48}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    data = {"pages": [{"page": 1, "lines": [dict(row), dict(frag)]}]}
    assert C.splice("x.pdf", data)[1] == 0


def test_a_stale_line_inside_the_taken_box_goes_with_it(monkeypatch):
    """heldout2 lib:7d0e122ab412 p391: the limits ours split off `\\sum` stayed
    behind as a section_header inside the display's box; the C line now holds
    them, so the stale copy goes (inkdrill-11)."""
    # (ours is given a `\left(` it never closes, so the split-fences trigger
    # fires and the stale-line rule is tested whatever trigger 6 does)
    disp = _ln(1, r"\[ Q(v) =^{n} \left( \sigma_{k} v_{k}^{2} = v_{1}^{2} - v^{2} - v^{2} . \]", 601, 2119, 864, 103)
    stale = dict(_ln(2, r"\textit{k}∑=1 $p+1 p+q$", 732, 2141, 720, 80), type="section_header")
    c = {"type": "math", "text": r"\[ Q(v)=\sum_{k=1}^{n}\sigma_{k}v_{k}^{2}=v_{1}^{2}-v_{p+1}^{2}-v_{p+q}^{2}. \]",
         "region": {"top_left_x": 598, "top_left_y": 2115, "width": 870, "height": 110}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    data = {"pages": [{"page": 1, "lines": [dict(disp), dict(stale)]}]}
    assert C.splice("x.pdf", data)[1] == 1
    assert [l["type"] for l in data["pages"][0]["lines"]] == ["math"]


def test_limits_ours_lost_on_a_big_operator_take_the_c_reading(monkeypatch):
    """heldout2 lib:7d0e122ab412 p391: ours `Q(v) =^{n} \\sigma_{k}..`, the C
    route `Q(v)=\\sum_{k=1}^{n}\\sigma_{k}..` (trigger 6)."""
    mine = [_ln(1, r"\[ Q(v) =^{n} \sigma_{k} v_{k}^{2} = v_{1}^{2} + v_{p}^{2} . \]", 601, 2119, 864, 103)]
    c = {"type": "math", "text": r"\[ Q(v)=\sum_{k=1}^{n}\sigma_{k}v_{k}^{2}=v_{1}^{2}+v_{p}^{2}. \]",
         "region": {"top_left_x": 598, "top_left_y": 2115, "width": 870, "height": 110}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in mine]}]}
    assert C.splice("x.pdf", data)[1] == 1


def test_a_binomial_ours_read_as_brackets_takes_the_c_reading(monkeypatch):
    """held-out lib:2e7715ad935a p202: ours `\\bigl(q2\\bigr)`, the C route
    `\\tbinom{q}{2}` (trigger 5 counts binomials)."""
    mine = [_ln(1, r"\[ f = \bigl(2q, 3\bigl(q2\bigr), q\bigr) \]", 700, 100, 300, 40)]
    c = {"type": "math", "text": r"\[ f=\left(2q,3\tbinom{q}{2},q\right) \]",
         "region": {"top_left_x": 690, "top_left_y": 95, "width": 320, "height": 50}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in mine]}]}
    assert C.splice("x.pdf", data)[1] == 1


def test_the_null_fence_balances():
    """state 153's C route reads held-out lib:8ca48a6a4709 p130 with
    `\\left.\\begin{pmatrix}..\\end{pmatrix}\\right|`: it must count 0."""
    assert C.fence_balance(r"\biggl\{\left.\begin{pmatrix}a\end{pmatrix}\right|x\biggr\}") == 0
    assert C.fence_balance(r"\left( x \right.") == 0


def test_a_line_holding_no_formula_does_not_block_the_c_reading(monkeypatch):
    """held-out lib:2ffb2566c9f4 p78: a line of ours across the whole row of
    `J_x = ..` held only blanks (the tag `(3.13)` stood apart); the same-row
    guard must not count it."""
    disp = _ln(1, r"\[ J_{x} = ( -i) \]", 530, 935, 444, 89)
    rows = dict(_ln(2, r"⎛ ⎞0 0 0", 794, 896, 180, 47), type="text")
    blank = dict(_ln(3, "   ", 125, 1032, 1270, 38), type="text")
    c = {"type": "math", "text": r"\[ J_{x}=-i\frac{dR_{x}}{d\varsigma}=\begin{pmatrix}0&0&0\\0&0&-i\\0&i&0\end{pmatrix} \]",
         "region": {"top_left_x": 125, "top_left_y": 896, "width": 849, "height": 158}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    data = {"pages": [{"page": 1, "lines": [dict(disp), rows, blank]}]}
    assert C.splice("x.pdf", data)[1] == 1


def test_a_line_with_a_formula_and_its_tag_still_counts():
    """Only a blank line or a tag alone is formula-free; `x = 1 (3.13)` and
    `$J_{x}$ (3.13)` still hold a formula."""
    assert C._no_formula("   ") and C._no_formula("  (3.13)") and C._no_formula("(A.4)")
    assert not C._no_formula("x = 1   (3.13)")
    assert not C._no_formula(r"$J_{x} = -i$  (3.13)")



def _g1(monkeypatch, ours, ctext):
    mine = [dict(_ln(1, ours, 700, 100, 300, 40), type="text")]
    c = {"type": "math", "text": ctext,
         "region": {"top_left_x": 690, "top_left_y": 95, "width": 320, "height": 50}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in mine]}]}
    return C.splice("x.pdf", data)[1]


def test_text_lines_that_are_a_display_take_a_better_c_reading(monkeypatch):
    """G1: a text line holding inline maths is ELIGIBLE; the C reading is taken
    where the evidence says it is better (here, a fraction ours read flat)."""
    assert _g1(monkeypatch, r"$X = 1/2$ oder $X = Y$", r"\[ X=\frac{1}{2}\quad\text{oder}\quad X=Y \]") == 1


def test_a_text_line_ours_read_well_is_not_replaced(monkeypatch):
    """board lib:b21e554b9232 p201: ours read the inline line exactly; G1 as a
    trigger of its own replaced it with a C display (0 -> 0.0037)."""
    assert _g1(monkeypatch, r"$f_{T}(t) f_{a}(u_{a}) = f_{a}(t u_{a})$, $h_{a} = s_{a}(t)$",
               r"\[ f_{T}(t)f_{a}(u_{a})=f_{a}(tu_{a}),h_{a}=s_{a}(t) \]") == 0

def test_a_prose_line_with_a_formula_is_not_g1():
    assert not C._mostly_inline_maths({"type": "text", "text": "The value $x$ is shown in the table above."})


def test_a_construct_ours_cannot_set_takes_the_c_reading(monkeypatch):
    r"""held-out lib:b5bb54d3f554 p163: ours `\sum^{\ast}`, the page and the C
    route `\sum\nolimits^{\ast}`; ours never writes \nolimits, so a C
    reading that has it is taken even where ours has structure. The same
    for staggered indices (lib:a30b60dd1ebb p16 `\mathbf{u}_{A}{}^{A'}`)."""
    for o, c_text in ((r"\[ \sigma^{2} \geq \sum^{\ast} p_{i} \]", r"\[ \sigma^{2}\geq\sum\nolimits^{\ast}p_{i} \]"),
                      (r"\[ \mathbf{u}_{A}^{A^{\prime}} = x^{2} \]", r"\[ \mathbf{u}_{A}{}^{A^{\prime}}=x^{2} \]")):
        mine = [_ln(1, o, 700, 100, 300, 30)]
        c = {"type": "math", "text": c_text,
             "region": {"top_left_x": 690, "top_left_y": 95, "width": 320, "height": 40}}
        monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
        monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
        monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
        data = {"pages": [{"page": 1, "lines": [dict(x) for x in mine]}]}
        out, n, _ = C.splice("x.pdf", data)
        assert n == 1 and out["pages"][0]["lines"][0]["text"] == c_text


def test_a_row_of_punctuation_is_no_row_of_displays(monkeypatch):
    r"""heldout2 sigma26-082 p22: ours `\[ = , = , = , \]`, the C route three
    lines `\[ , \]` on its row; taken, the `=` signs were lost."""
    ours = [_ln(1, r"\[ = , = , = , \]", 300, 500, 600, 30)]
    cs = [{"type": "math", "text": r"\[ , \]",
           "region": {"top_left_x": 300 + 200 * k, "top_left_y": 500, "width": 150, "height": 30}}
          for k in range(3)]
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: cs)
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in ours]}]}
    assert C.splice("x.pdf", data)[1] == 0


def test_a_row_of_c_displays_takes_the_stale_fragment_inside_it(monkeypatch):
    r"""held-out lib:a30b60dd1ebb p16: a fragment `\[ B^{\prime} \]` of ours
    lay inside the row's first C box and stayed, the `B'` set twice."""
    ours = [_ln(1, r"\[ \mathbf{u}_{A}=|x|^{2}, \mathbf{u}^{B}=|x|^{2} \]", 241, 626, 1041, 41),
            _ln(2, r"\[ B^{\prime} \]", 500, 628, 20, 20)]
    a = {"type": "math", "text": r"\[ \mathbf{u}_{A}{}^{B^{\prime}}=|x|^{2}, \]",
         "region": {"top_left_x": 241, "top_left_y": 626, "width": 314, "height": 41}}
    b = {"type": "math", "text": r"\[ \mathbf{u}^{B}=|x|^{2}. \]",
         "region": {"top_left_x": 629, "top_left_y": 626, "width": 300, "height": 41}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [a, b])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in ours]}]}
    out, n, _ = C.splice("x.pdf", data)
    assert [l["text"] for l in out["pages"][0]["lines"]] == [
        "\\[\n\\mathbf{u}_{A}{}^{B^{\\prime}}=|x|^{2}, \\qquad \\mathbf{u}^{B}=|x|^{2}.\n\\]"]


@pytest.mark.parametrize("gap, space", [(82, r"\qquad"), (44, r"\quad"), (134, r"\hspace{3.36em}")])
def test_the_gap_of_a_row_is_the_pages(gap, space):
    """arxiv.0806.1585 p31: 82 px at 38 px type is \\qquad and the comma's thin space."""
    row = [{"text": r"\[ a=b, \]", "region": {"top_left_x": 100, "top_left_y": 10, "width": 100, "height": 40}},
           {"text": r"\[ c=d \]", "region": {"top_left_x": 200 + gap, "top_left_y": 12, "width": 80, "height": 30}}]
    assert C._one_row(row, 38)["text"] == "\\[\na=b, %s c=d\n\\]" % space


def test_a_flat_reading_of_a_matrix_takes_the_c_reading(monkeypatch):
    r"""heldout2 0210081 p11: ours `\biggl( -2i\pi P 0i \biggr)` with no script
    or fraction, the C route a pmatrix and an over-arrow; neither had a
    script, so "flat" never fired. Stacked structure counts."""
    mine = [_ln(1, r"\[ = \bigl(\lambda \lambda\bigr)\cdot\biggl( -2i\pi P 0i \biggr)\cdot-\rightarrow H(x). \]", 700, 100, 400, 60)]
    c = {"type": "math", "text": r"\[ =\bigl(\lambda\overline{\lambda}\bigr)\cdot\begin{pmatrix}-2\pi P&i\\i&0\end{pmatrix}\cdot\overrightarrow{H}(x). \]",
         "region": {"top_left_x": 690, "top_left_y": 95, "width": 420, "height": 70}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in mine]}]}
    out, n, _ = C.splice("x.pdf", data)
    assert n == 1 and out["pages"][0]["lines"][0]["text"] == c["text"]


def test_a_space_command_is_no_symbol_of_the_reading():
    """c6b9d2e8 writes a measured gap as `\\hspace{1.37em}`. Counted as six symbols and five letters or
    digits, it kept our split matrix rows against the C reading (heldout2 lib:31f55b2d27c8 p4, 2/2 -> 1/2)
    and kept a display's limit row `p+1\\hspace{4.94em}p+q` as a stray header beside it (lib:7d0e122ab412
    p391, 6/10 -> 5/10)."""
    from pdfdrill import cdisplay
    spaced = r"a\quad a\hspace{1.37em}b\hspace{1.22em}.\,.\,.\ \;b\qquad c\!d"
    assert cdisplay._symbols(spaced) == cdisplay._symbols("a a b . . . b c d")
    assert cdisplay._alnum(r"p+1\hspace{4.94em}p+q") == cdisplay._alnum("p+1 p+q")


@pytest.mark.parametrize("ours, taken", [
    (r"$T_{0}$ and \textbf{W} $= s^{\prime}$ where $x$", 1),      # left in pieces
    (r"\[ T_{0} = s^{\prime} \]", 0),                             # one formula, with structure: ours stays
])
def test_a_display_ours_left_in_pieces_takes_the_c_reading(monkeypatch, ours, taken):
    """held-out lib:8ca48a6a4709 p130: a display typed `math` but set as
    `$..$ and $..$ where $..$`, its matrices beside it as stray rows."""
    c = {"type": "math", "text": r"\[ T_{0}=x\quad\text{and}\quad W=s^{\prime}\quad\text{where}\quad x \]",
         "region": {"top_left_x": 255, "top_left_y": 1422, "width": 966, "height": 84}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    data = {"pages": [{"page": 1, "lines": [_ln(1, ours, 255, 1422, 966, 84)]}]}
    assert C.splice("x.pdf", data)[1] == taken


@pytest.mark.parametrize("c, want", [
    (r"2\equiv5+5(\mod8),", r"2\equiv5+5\pmod{8},"),
    (r"a\equiv b(\mod p^2)", r"a\equiv b\pmod{p^2}"),
    (r"a_{4}-a_{5}\quad (\mod3).", r"a_{4}-a_{5}\pmod{3}."),                # \pmod sets the quad itself
    (r"f(\mod\pi)", r"f\pmod{\pi}"),
    (r"\frac{\pi}{4}\quad \mod\pi,", r"\frac{\pi}{4}\quad \mod\pi,"),       # no bracket: \mod stays
    (r"(\models x)", r"(\models x)"),
])
def test_a_bracketed_mod_is_pmod(c, want):
    """held-out lib:5fd87021b5be p166: `(\\mod8)` sets 18mu inside the bracket."""
    assert C._pmod(c) == want


@pytest.mark.parametrize("c_text, taken", [
    (r"\[ \mathbf{T}_{0}[s]=\biggl\{\left.\begin{pmatrix}\xi&0\\0&\xi^{q}\end{pmatrix}\right|\xi^{q^{2}}=\xi\biggr\} \]", True),
    # a C line left as plain text, and one that hung a script on a bracket: ours stands
    ("T0[s] = { 0 0 q | 2 = }", False),
    (r"\[ \mathbf{T}_{0}[s]=\biggl\{(^{\xi}) 0 0 \xi^{q}\xi^{q^{2}}=\xi\biggr\} \]", False)])
def test_rows_of_a_matrix_beside_its_line_take_the_c_reading(monkeypatch, c_text, taken):
    """Held-out lib:8ca48a6a4709 p130: ours reads the scripts of the display, so it is not flat, and its one line covers the
    rows of the matrix, so they count as one row."""
    ours = [_ln(1, r"\[ T0[s] = \biggl\{\biggl( \biggr) \mid \xi^{q^{2}} = \xi \biggr\} \]", 469, 1637, 539, 84),
            _ln(2, r"\[ \xi 0 \]", 620, 1642, 127, 47), _ln(3, r"\[ 0 \xi^{q} \]", 620, 1686, 85, 31)]
    whole = {"type": "math", "text": c_text, "region": {"top_left_x": 469, "top_left_y": 1637, "width": 539, "height": 84}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [whole])
    out, n, _ = C.splice("x.pdf", {"pages": [{"page": 1, "lines": ours}]})
    assert (n == 1) is taken and ([l["text"] for l in out["pages"][0]["lines"]] == [c_text]) is taken


def _spliced(monkeypatch, ours, c_text, box):
    whole = {"type": "math", "text": c_text, "region": dict(zip(("top_left_x", "top_left_y", "width", "height"), box))}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [whole])
    out, n, _ = C.splice("x.pdf", {"pages": [{"page": 1, "lines": [dict(x, font_size=38) for x in ours]}]})
    return n, [l["text"] for l in out["pages"][0]["lines"]]


def test_the_bars_of_a_matrix_of_columns_take_the_c_reading(monkeypatch):
    """The page after lib:daabfbd3281b p32: the rows `| | |` reach over the edge of the display's line, and hold no letter."""
    c = r"\[ =\sum_{\sigma\in S_{n}}D(\begin{bmatrix}|\quad |\\e_{\sigma(1)}e_{\sigma(n)}\\|\quad |\end{bmatrix}) \]"
    ours = [_ln(1, r"\[ = \sum\limits_{\sigma\in S_{n}} D\quad e_{\sigma(1)}\;e_{\sigma(n)} \]", 780, 1642, 819, 80),
            _ln(2, r"\[ \left(\quad\mid\qquad\mid\quad\right] \]", 1268, 1604, 391, 63), _ln(3, r"\[ \mid\qquad\mid \]", 1355, 1699, 217, 29)]
    assert _spliced(monkeypatch, ours, c, (780, 1604, 879, 125)) == (1, [c])


ROOT_C = r"\[ \frac{\sqrt{\pi}}{2}\frac{\Gamma(n)}{\Gamma(m)}=\int_{0}^{1}x \]"
ROOT_OURS = r"\[ \frac{\overline{\pi}}{2} \frac{\Gamma( n )}{\Gamma( m )} = \int_{0}^{1} x \]"


@pytest.mark.parametrize("above, n, text", [
    (r"um zu zeigen, dass $\surd$", 1, "um zu zeigen, dass"),
    # the page has no root sign that ours left over: a root only the C reading has is not believed
    ("um zu zeigen, dass", 0, "um zu zeigen, dass")])
def test_a_lost_root_takes_the_c_reading_where_the_page_has_its_sign(monkeypatch, above, n, text):
    """heldout2 lib:f0f0b38843de p2: the sign hangs from its top edge and went to the end of the text line above."""
    ours = [_ln(1, above, 345, 659, 1380, 132, typ="text"), _ln(2, ROOT_OURS, 848, 747, 487, 100)]
    assert _spliced(monkeypatch, ours, ROOT_C, (831, 747, 504, 100)) == (n, [text, ROOT_C if n else ROOT_OURS])


@pytest.mark.parametrize("second, x, taken", [
    (r"\[ = \int_{0}^{1} y \]", 1053, 1),          # 15 px after the first piece, the em is 38
    (r"\[ y = \int_{0}^{1} y \]", 1120, 0),        # two displays beside each other
    (r"\[ (3.12) \]", 1053, 0)])                     # the equation's number
def test_a_display_in_pieces_on_one_row_takes_the_c_reading(monkeypatch, second, x, taken):
    ours = [_ln(1, r"\[ \frac{\Gamma( n )}{\Gamma( m )} \]", 848, 747, 190, 100), _ln(2, second, x, 747, 282, 96)]
    c = r"\[ \frac{\Gamma(n)}{\Gamma(m)}" + (r"=\int_{0}^{1}y \]" if "int" in second else r"(3.12) \]")
    n, texts = _spliced(monkeypatch, ours, c, (831, 747, 1402 - 831, 100))
    assert n == taken and len(texts) == 2 - taken


def test_a_pair_of_tall_brackets_over_its_display_takes_the_c_reading(monkeypatch):
    """1808.09800 p2: the root stands alone in a line of ours that covers the display; the same with tall brackets."""
    c = r"\[ \Omega(x)=\sqrt{1+\Bigl(\frac{l}{x}\Bigr)^{2}}, \]"
    ours = [_ln(1, r"\[ \Omega(x) =\quad 1 + \Bigl( \frac{l}{x} \Bigr)^{2}, \]", 500, 700, 400, 90), _ln(2, r"\[ \sqrt{} \]", 640, 690, 250, 100)]
    assert _spliced(monkeypatch, ours, c, (500, 690, 400, 100)) == (1, [c])


@pytest.mark.parametrize("inner, c_text, n", [
    # a sum over its limit read as a binomial is no fraction ours lost
    (r"\bigoplus\limits_{i} R_{i}",
     r"\[ A^{\mathrm{total}}=\sum_{R_{i}\in\mathrm{Left}}A(R_{i})=A\binom{\bigoplus R_{i}}{i}. \]", 0),
    # a binomial coefficient still is one, where ours read it flat (as `\bigl(q2\bigr)` for `\tbinom{q}{2}`).
    # Ours has no `\bigoplus\limits` here: a C reading that drops a limit ours read is refused for that alone.
    (r"n\,i",
     r"\[ A^{\mathrm{total}}=\sum_{R_{i}\in\mathrm{Left}}A(R_{i})=A\binom{n}{i}. \]", 1)])
def test_an_operator_over_its_limit_read_as_a_binomial_is_no_fraction(monkeypatch, inner, c_text, n):
    """1511.08771 p73: ours `A\\,\\Biggl(\\bigoplus\\limits_{i} R_{i}\\Biggr)`, the C route `A\\binom{\\bigoplus R_{i}}{i}`"""
    ours = [_ln(1, r"\[ A^{\mathrm{total}} = \sum\limits_{R_{i}\in\mathrm{Left}} A(R_{i}) = A\,\Biggl(" + inner + r"\Biggr)\,. \]",
                729, 1155, 616, 117)]
    assert _spliced(monkeypatch, ours, c_text, (729, 1155, 616, 117))[0] == n


@pytest.mark.parametrize("c_text, n", [
    (r"\[ ZG(\tau)=-\frac{4}{\pi}\sqrt{\frac{2ip}{\tau}}\int_{0}^{\infty}du \]", 1),
    # a C reading with a character it could not read is no better reading than ours, which read them all
    ("\\[ ZG(\\tau)=�\\frac{4}{\\pi}\\sqrt{\\frac{2ip}{\\tau}}\\int_{0}^{\\infty}du \\]", 0)])
def test_a_c_reading_with_an_unread_character_is_not_taken(monkeypatch, c_text, n):
    """held-out lib:a5bfafbb1e44 p8: the C route wrote U+FFFD for a minus ours reads, and the splice took it"""
    ours = [_ln(1, r"\[ ZG(\tau) = -\pi4 \sqrt{2\tau} ip \int_{0}^{\infty} du \]", 700, 100, 400, 40)]
    assert _spliced(monkeypatch, ours, c_text, (690, 95, 420, 50))[0] == n


def test_the_c_reading_takes_the_gap_ours_measured_after_a_comma():
    r"""held-out Uebung_02 p1: the C reading has the matrices right and no gap after each comma, ours the gaps
    (`\,,\hspace{0.67em}B`); the judge put each of B, C, E 0.67 em to the left"""
    from pdfdrill.cdisplay import _comma_gaps
    c = r"\[ A:=\begin{pmatrix}1&0\\2&1\end{pmatrix},B:=\begin{pmatrix}1&0\end{pmatrix}, \]"
    o = (r"\[ A := \Biggl(\begin{matrix}1 & 0 \\ 2 & 1\end{matrix}\Biggr)\,,\hspace{0.67em}B := \left(\!(1\quad0)\!\right)"
         r"\,, \]")
    assert _comma_gaps(c, [o]) == (r"\[ A:=\begin{pmatrix}1&0\\2&1\end{pmatrix},\hspace{0.67em}B:="
                                   r"\begin{pmatrix}1&0\end{pmatrix}, \]")
    # a narrow gap is the maths' own, and a comma inside a matrix or braces is none of these
    assert _comma_gaps(r"\[ f(x,y) = 0 \]", [r"\[ f(x,\hspace{0.2em}y) = 0 \]"]) == r"\[ f(x,y) = 0 \]"
    # as many commas on both sides, or nothing is taken
    assert _comma_gaps(r"\[ a,b,c \]", [r"\[ a,\quad b \]"]) == r"\[ a,b,c \]"
