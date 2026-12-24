r"""A LaTeX text without boxes goes into a reading's lines by its letters (T-0214, the scan route).

A provider's LaTeX export of a scan has the content and no geometry; the reading of the scan has the geometry and
garbled content. Every fixture here is invented: two pages, the reading's prose misspelt the way a scan reader
misspells it, its maths unusable.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfdrill.latexin import byletters as B


def _ln(i, typ, text, y, h=40):
    return {"id": i, "type": typ, "text": text,
            "region": {"top_left_x": 100, "top_left_y": y, "width": 1500, "height": h}}


def _reading():
    p1 = [_ln("a1", "page_info", "Wendel, on rings", 50),
          _ln("a2", "text", "Let us consider a rlng whose units forrn", 200),
          _ln("a3", "text", "a group, and write", 260),
          _ln("a4", "math", "\\(x_{j}^{-}=..\\)", 330),
          _ln("a5", "math", "\\(+ g ..\\)", 380),
          _ln("a6", "text", "for its norm. Then we find the forrnula", 450),
          _ln("a7", "math", "1. \\(Nx = ..\\)", 510),
          _ln("a8", "text", "which closes the flrst part and the", 580),
          _ln("a9", "math", "\\(\\sum ..\\)", 640)]
    p2 = [_ln("b1", "text", "Wendel, on rlngs", 50),
          _ln("b2", "text", "2", 55),
          _ln("b3", "text", "second part opens here with a new clairn", 200)]
    return {"pages": [{"page": 1, "lines": p1}, {"page": 2, "lines": p2}]}


TEX = r"""Let us consider a ring whose units form a group, and write

$$
\begin{aligned}
& x_{j}=y_{j}+z_{j} \\
& +g_{j}
\end{aligned}
$$

for its norm. Then we find the formula 1. $N x=x \bar{x}$ which closes the first part and the

$$
\sum_{i=1}^{n} a_{i}
$$

second part opens here with a new claim
"""


def _out():
    out, counts = B.place(TEX, _reading())
    lines = {l["id"]: l for p in out["pages"] for l in p["lines"]}
    return out, counts, lines


def test_prose_takes_the_latex_words_in_the_readings_lines():
    _, _, L = _out()
    assert L["a2"]["text"] == "Let us consider a ring whose units form"
    assert L["a3"]["text"] == "a group, and write"
    assert L["b3"]["text"] == "second part opens here with a new claim"
    assert L["a2"]["region"]["top_left_y"] == 200 and L["a2"]["source"] == "latex"


def test_a_display_over_two_lines_is_one_line_with_both_regions():
    _, _, L = _out()
    assert "a5" not in L
    d = L["a4"]
    assert d["type"] == "math" and d["text"].startswith("\\[\\begin{aligned}")
    assert d["merged_ids"] == ["a5"]
    assert d["region"]["top_left_y"] == 330 and d["region"]["height"] == 380 + 40 - 330


def test_a_numbered_display_written_inline_moves_to_its_own_line():
    _, _, L = _out()
    assert L["a6"]["text"] == "for its norm. Then we find the formula"
    assert L["a7"]["text"] == "1. \\(N x=x \\bar{x}\\)"


def test_a_display_does_not_take_the_next_pages_running_head():
    """The display before the page break has one free line on its own page; the running head and page number of the
    next page, typed `text` by the reading, stay where they are with the reading's own text."""
    out, _, L = _out()
    assert L["a9"]["text"] == "\\[\\sum_{i=1}^{n} a_{i}\\]" and "merged_ids" not in L["a9"]
    assert L["b1"]["text"] == "Wendel, on rlngs" and L["b1"]["source"] == "reading"
    assert L["b2"]["source"] == "reading"
    assert [l["id"] for l in out["pages"][1]["lines"]] == ["b1", "b2", "b3"]


def test_page_furniture_keeps_the_readings_text_and_every_line_keeps_a_region():
    out, counts, L = _out()
    assert L["a1"]["text"] == "Wendel, on rings" and L["a1"]["source"] == "reading"
    assert all(l.get("region") for p in out["pages"] for l in p["lines"])
    assert counts["lines_in"] == 12 and counts["lines_out"] == 11 and counts["displays"] == 2


def test_the_reading_is_not_changed():
    r = _reading()
    before = repr(r)
    B.place(TEX, r)
    assert repr(r) == before


def test_a_display_number_the_latex_dropped_is_kept_from_the_reading():
    r"""The provider's display has no number; the reading read "4." at the start of a line under it."""
    reading = {"pages": [{"page": 1, "lines": [
        _ln("c1", "text", "and so we flnd", 100),
        _ln("c2", "math", "\\(y = ..\\)", 160),
        _ln("c3", "text", "4. x(..)", 210),
        _ln("c4", "text", "which ends the proof", 280)]}]}
    tex = "and so we find\n\n$$\ny=\\frac{1}{x}\n$$\n\nwhich ends the proof\n"
    out, counts = B.place(tex, reading)
    d = out["pages"][0]["lines"][1]
    assert d["text"] == "\\[y=\\frac{1}{x} \\tag{4.}\\]" and d["merged_ids"] == ["c3"]
    assert counts["tags_from_reading"] == 1


def test_a_display_that_has_its_number_takes_none():
    reading = {"pages": [{"page": 1, "lines": [
        _ln("c1", "text", "and so we flnd", 100),
        _ln("c2", "math", "4. \\(y = ..\\)", 160),
        _ln("c4", "text", "which ends the proof", 280)]}]}
    tex = "and so we find\n\n$$\n\\text { 4. } \\quad y=\\frac{1}{x}\n$$\n\nwhich ends the proof\n"
    out, counts = B.place(tex, reading)
    assert "\\tag" not in out["pages"][0]["lines"][1]["text"] and counts["tags_from_reading"] == 0


def test_a_row_break_with_spacing_is_not_a_display():
    r"""`\\[0pt]` ends a row of a tabular set in the prose; its `\[` is not a display, or the display runs to the
    next `\]` and takes everything between, headers included."""
    tex = ("Some prose.\n\\begin{tabular}{c}\na \\\\[0pt]\nb\n\\end{tabular}\n\n"
           "\\section*{2. Next part}\nMore prose with $x$ and\n\\[\ny=1\n\\]\nend.\n")
    us = B.units(tex)
    assert [k for k, _ in us].count("display") == 1
    assert ("header", "Next") in us and ("word", "More") in us
    assert ("display", "\\[y=1\\]") in us


def test_a_display_environment_is_a_display_kept_verbatim_with_its_tag():
    r"""A provider writes a numbered display as a top-level environment; its maths is not prose, and its \tag stays."""
    reading = {"pages": [{"page": 1, "lines": [
        _ln("e1", "text", "For a and b let", 100),
        _ln("e2", "math", "\\(u(z) = ..\\)", 160),
        _ln("e3", "text", "(1.2.1)", 165, h=30),
        _ln("e4", "text", "be the cross ratlo.", 240)]}]}
    env = "\\begin{gather*}\nu(z)=\\frac{z-a}{z-b} \\tag{1.2.1}\n\\end{gather*}"
    tex = "For $a$ and $b$ let\n\n" + env + "\n\nbe the cross ratio.\n"
    us = B.units(tex)
    assert ("display", env) in us and not any(k == "word" and "frac" in t for k, t in us)
    out, counts = B.place(tex, reading)
    d = out["pages"][0]["lines"][1]
    assert d["text"] == env and d["type"] == "math" and d["merged_ids"] == ["e3"]
    assert counts["tags_from_reading"] == 0


def test_an_inline_formula_that_opens_a_line_is_placed_on_that_line():
    r"""The provider's inline maths is aligned by its letters (command names left out), as the reading writes its own
    as LaTeX: a formula that opens the second line goes there, not to the end of the first with the word before it."""
    reading = {"pages": [{"page": 1, "lines": [
        _ln("f1", "text", "Then there is a map", 100),
        _ln("f2", "text", "\\(g: B\\rightarrow C\\) such that the square", 140),
        _ln("f3", "text", "commutes.", 180)]}]}
    tex = "Then there is a map $g: B^{\\prime} \\rightarrow C$ such that the square commutes.\n"
    out, _ = B.place(tex, reading)
    L = {l["id"]: l for l in out["pages"][0]["lines"]}
    assert L["f1"]["text"] == "Then there is a map"
    assert L["f2"]["text"] == "\\(g: B^{\\prime} \\rightarrow C\\) such that the square"


def test_a_word_the_print_hyphenated_is_split_where_the_page_breaks_it():
    """The provider writes the word whole; the reading's line ends in a hyphen. Each line keeps its own part."""
    reading = {"pages": [{"page": 1, "lines": [
        _ln("h1", "text", "the proof is a simple construc-", 100),
        _ln("h2", "text", "tion, which we omit.", 140)]}]}
    out, _ = B.place("the proof is a simple construction, which we omit.\n", reading)
    L = {l["id"]: l["text"] for l in out["pages"][0]["lines"]}
    assert L == {"h1": "the proof is a simple construc-", "h2": "tion, which we omit."}


def test_no_space_between_a_formula_and_its_punctuation():
    r"""The provider sets `$E$ .`; the print sets `E.`, and the line keeps the print's spacing."""
    reading = {"pages": [{"page": 1, "lines": [_ln("p1", "text", "the bundle \\(E\\). It is stable", 100)]}]}
    out, _ = B.place("the bundle $E$ . It is stable\n", reading)
    assert out["pages"][0]["lines"][0]["text"] == "the bundle \\(E\\). It is stable"


def test_a_numbered_formula_on_a_line_of_its_own_stays_there():
    r"""Its letters put "7. $D f(x)=..$" on its own line; a free line below (a stray mark the reading typed) does not
    pull it down, as it pulls a formula set at the end of a prose line."""
    reading = {"pages": [{"page": 1, "lines": [
        _ln("n1", "text", "we have this simple formula:", 100),
        _ln("n2", "text", "\\(7.Dfx=\\frac{1}{x}gx\\)", 140),
        _ln("n3", "text", "1 #", 180)]}]}
    out, _ = B.place("we have this simple formula: 7. $D f(x)=\\frac{1}{x} g(x)$ .\n", reading)
    L = {l["id"]: l for l in out["pages"][0]["lines"]}
    assert L["n2"]["text"] == "7. \\(D f(x)=\\frac{1}{x} g(x)\\)." and L["n3"]["source"] == "reading"


def test_a_short_word_between_two_displays_does_not_take_the_second_display_s_lines():
    """`.. on a \\[A\\] et \\[D\\] et en ..`: the first "et" has no line of its own. Taken for the line of the
    prose after it, it gave the first display every free line and set the second on the prose line."""
    reading = {"pages": [{"page": 1, "lines": [
        _ln("h", "math", "\\[II. Pour \\lambda=2 on a A_p=\\frac{1}{2}\\]", 100),
        _ln("d1", "math", "\\[ e D f(x)=g h \\]", 140),
        _ln("d2", "text", "qx , - r", 170),
        _ln("t", "text", "et en renversant l'ordre des termes :", 210)]}]}
    tex = ("II. Pour $\\lambda=2$ on a\n\\[A_{p}=\\frac{1}{2}\\]\net\n"
           "\\[\\begin{aligned} D f(x) & =g \\\\ & = h\\end{aligned}\\]\net en renversant l'ordre des termes :\n")
    out, _ = B.place(tex, reading)
    L = {l["id"]: l for l in out["pages"][0]["lines"]}
    assert L["t"]["text"] == "et en renversant l'ordre des termes :"
    assert L["d1"]["text"].startswith("et \\[\\begin{aligned} D f(x)") and L["d1"]["merged_ids"] == ["d2"]
    assert L["h"]["text"] == "II. Pour \\(\\lambda=2\\) on a \\[A_{p}=\\frac{1}{2}\\]"


def test_a_title_is_a_heading_and_an_author_line_its_words():
    """MathPix's Markdown sets an article's title and byline as `\\title{..}` and `\\author{..}`: neither command is
    text of the page"""
    us = B.units("\\title{\nOn the growth of entire functions.\n}\n\n\\author{\n(By A. Writer, at Lund.)\n}\n\nWe begin.\n")
    assert us[:6] == [("header", "On"), ("header", "the"), ("header", "growth"), ("header", "of"), ("header", "entire"),
                      ("header", "functions.")]
    assert [t for _, t in us[6:]] == ["(By", "A.", "Writer,", "at", "Lund.)", "We", "begin."]


def test_a_row_break_inside_an_inline_array_is_kept():
    us = B.units("and $\\left(\\begin{array}{cc}A & B \\\\ 0 & D\\end{array}\\right)=0$ if \\\\ so\n")
    assert ("inline", "\\left(\\begin{array}{cc}A & B \\\\ 0 & D\\end{array}\\right)=0") in us
    assert [t for k, t in us if k == "word"] == ["and", "if", "so"]


def test_a_display_and_the_prose_under_it_in_one_tall_reading_line_are_set_apart():
    """The reading set a display and the prose line under it as ONE line, a box several text lines tall. The display
    has no free line of its own; hung on the prose line above, it left a text line spanning two printed lines. It takes
    the box's upper part, and the prose keeps one line height at the bottom."""
    def ln(i, kind, text, y, h):
        return {"id": i, "type": kind, "text": text,
                "region": {"top_left_x": 100, "top_left_y": y, "width": 1800, "height": h}}
    reading = {"pages": [{"page": 1, "lines": [
        ln("l1", "text", "To give an example let the function be chosen as follows here", 100, 60),
        ln("l2", "text", "and then we obtain in this case the expansion", 180, 62),
        ln("m1", "math", "\\[ Dn ex a mu Let us write for brevity \\]", 260, 300),
        ln("l3", "text", "the sums which come up again and again below", 580, 60)]}]}
    tex = ("To give an example let the function be chosen as follows here and then we obtain in this case the expansion\n"
           "\\[\nD^{n}(e^{x}+a)^{\\mu}=\\sum_{p} A_{p}\n\\]\nLet us write for brevity the sums which come up again and again below\n")
    out, _ = B.place(tex, reading)
    lines = out["pages"][0]["lines"]
    assert [x["type"] for x in lines] == ["text", "text", "math", "text", "text"]
    d, t = lines[2], lines[3]
    assert d["text"].startswith("\\[") and "D^{n}" in d["text"] and "D^{n}" not in lines[1]["text"]
    assert t["text"] == "Let us write for brevity"
    assert d["region"]["top_left_y"] == 260 and t["region"]["height"] == 60
    assert t["region"]["top_left_y"] + 60 == 560 and d["region"]["height"] == 240


def test_a_tall_prose_line_under_a_display_gives_its_upper_part_to_the_display():
    """The reading set a display's second row and the prose line under it as one box: the prose keeps one line height
    at the box's bottom, and the display's box grows down over the rest."""
    def ln(i, kind, text, y, h):
        return {"id": i, "type": kind, "text": text,
                "region": {"top_left_x": 100, "top_left_y": y, "width": 1800, "height": h}}
    reading = {"pages": [{"page": 1, "lines": [
        ln("l1", "text", "it follows that the derivative will take the form", 100, 60),
        ln("l2", "math", "\\[ Dn f = A1 x f \\]", 180, 70),
        ln("l3", "text", "plus An x or else this one here:", 260, 150),
        ln("l4", "text", "where the coefficients are numbers", 420, 60),
        ln("l5", "text", "which do not depend on the function", 490, 62)]}]}
    tex = ("it follows that the derivative will take the form\n\\[\nD^{n} f=A_{1} x f+\\cdots+A_{n} x f\n\\]\n"
           "or else this one here: where the coefficients are numbers which do not depend on the function\n")
    out, _ = B.place(tex, reading)
    lines = out["pages"][0]["lines"]
    t = next(x for x in lines if x["text"].startswith("or else"))
    d = next(x for x in lines if x["type"] == "math")
    m = 62                                 # the page's median text-line height: 60, 60, 62, 150
    assert t["region"]["top_left_y"] == 410 - m and t["region"]["height"] == m
    assert d["region"]["top_left_y"] == 180 and d["region"]["top_left_y"] + d["region"]["height"] == 410 - m


def test_a_number_that_opens_the_next_printed_line_goes_with_it():
    """"(2.4)" has no letters and is not aligned; it opened the next printed line and was put at the end of the one
    before. The reading's own next line starts with its digits."""
    def ln(i, text, y):
        return {"id": i, "type": "text", "text": text,
                "region": {"top_left_x": 100, "top_left_y": y, "width": 1800, "height": 60}}
    reading = {"pages": [{"page": 1, "lines": [
        ln("l1", "then the two forms define one class up to a factor", 100),
        ln("l2", "(2.4) Remark. If the lattice is given by its basis then", 180),
        ln("l3", "the class is determined by the basis alone here", 260)]}]}
    tex = "then the two forms define one class up to a factor. (2.4) Remark. If the lattice is given by its basis then the class is determined by the basis alone here\n"
    out, _ = B.place(tex, reading)
    t = [x["text"] for x in out["pages"][0]["lines"]]
    assert t[0] == "then the two forms define one class up to a factor."
    assert t[1].startswith("(2.4) Remark.")


def _row(i, kind, text, y, h=60):
    return {"id": i, "type": kind, "text": text, "region": {"top_left_x": 100, "top_left_y": y, "width": 1800, "height": h}}


def test_a_formula_too_short_to_vote_opens_the_next_line_where_the_reading_starts_it():
    """"$(B,[\\psi]) / \\sim$" has one letter and does not vote; it rode with the word before. The reading's next line
    opens with letters nothing matched (its garbled reading of the formula), and the line before ends on matched
    letters: the formula and the full stop after it open the next line."""
    reading = {"pages": [{"page": 1, "lines": [
        _row("l1", "text", "they define a single equivalence class of pairs", 100),
        _row("l2", "text", "(8, Lw1)-. Here \\(B\\) is a torus and its polarization", 180)]}]}
    tex = "they define a single equivalence class of pairs $(B,[\\psi]) / \\sim$. Here $B$ is a torus and its polarization\n"
    out, _ = B.place(tex, reading)
    t = [x["text"] for x in out["pages"][0]["lines"]]
    assert t[0] == "they define a single equivalence class of pairs"
    assert t[1].startswith("\\((B,[\\psi]) / \\sim\\).")


def test_a_display_read_as_garbled_text_lines_keeps_them_and_the_word_after_it_follows():
    """The reading typed a display's rows as text, garbled. The word after the display ("etc.") matched letters in the
    first row and took it; with no free line left, the display was hung on the prose line before it. It is a line
    of its own over the reading's maths-only rows."""
    reading = {"pages": [{"page": 1, "lines": [
        _row("l1", "text", "by repeated differentiation one finds the following:", 100),
        _row("l2", "text", "\\(Dg(e^{t})=e^{t}c\\)", 180),
        _row("l3", "text", "\\(D^{2}g(e^{t})=e^{t}g^{\\prime}+e^{2t}g\\)", 260),
        _row("l4", "text", "and in general the rule holds for every order of it", 340)]}]}
    tex = ("by repeated differentiation one finds the following:\n\\[\n\\begin{aligned}\nD g(e^{t}) & =e^{t} g^{\\prime}(e^{t}), \\\\\n"
           "D^{2} g(e^{t}) & =e^{t} g^{\\prime}(e^{t})+e^{2 t} g^{\\prime \\prime}(e^{t})\n\\end{aligned}\n\\]\n"
           "etc. and in general the rule holds for every order of it\n")
    out, _ = B.place(tex, reading)
    t = [x["text"] for x in out["pages"][0]["lines"]]
    assert t[0] == "by repeated differentiation one finds the following:"
    assert t[1].startswith("\\[") and "D^{2} g" in t[1]
    d = out["pages"][0]["lines"][1]
    assert d["type"] == "math" and d["region"]["top_left_y"] == 180 and d["region"]["height"] == 140
    assert [x["id"] for x in out["pages"][0]["lines"]] == ["l1", "l1d", "l2", "l4"]   # l3, garbled, is taken over
