r"""Displays whose names are words, and displays that fill a narrow column: the broad T1 sample's largest cause of a formula
not found (20 of the first 34, 2026-12-13): 2104.03466 p6, 1909.00741 p4, 2001.04170 p4, 1705.09391 p4, 1705.02519 p4."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import docmodel_six as dm, project_mmd as mmd, texmap as T

ROMAN, ITALIC, BOLD, MATHS = "A+NimbusRomNo9L-Regu", "A+CMMI10", "A+NimbusRomNo9L-Medi", "A+CMSY10"


def line(text, x=100.0, base=500.0, size=10.0, font=ROMAN, step=5.0):
    """One glyph a character; a blank is a gap; `|` in front of a letter sets it in maths italic, `*` in bold."""
    gs, face = [], None
    for c in text:
        if c in "|*":
            face = ITALIC if c == "|" else BOLD
            continue
        if c == " ":
            x += 3.0
            continue
        f = face or font
        fam = T.family_of(f)
        gs.append(dm.GlyphNode(id=f"g{x}_{base}", page=1, rect=(x, base - 2, x + step, base + 8), text=c, cid=0, glyphname=c, fontname=f, family=fam,
                               size=size, tex=T.project(fam, c, 0, f), matrix=(1, 0, 0, 1, x, base), stream=len(gs)))
        x, face = x + step, None
    return dm.LineNode(id=f"l{base}", page=1, rect=(gs[0].rect[0], base - 2, gs[-1].rect[2], base + 8), type="text", glyphs=gs, rules=[])


def named(text):
    ln = line(text)
    got = dm._named_functions(ln.glyphs, lambda g: g.is_math)
    return "".join(g.text for g in ln.glyphs if id(g) in got)


def test_words_that_take_arguments_are_names():
    assert named("Attention(*S,*V) = Softmax(*S)*V") == "Attention(S,V)=Softmax(S)V"
    assert named("srel(|l,|k) = cosine(|l,|k) if |l = |k") == "srel(l,k)=cosine(l,k)l=k"     # `if` stays a word


def test_bold_letters_are_no_words():
    assert named("*a + *b = *c") == "a+b=c"


@pytest.mark.parametrize("prose", [
    "Let Attention(|S) = |x", "the cost(|x) = 3 of it", "where f(|x) = 1", "Attention(|S) is large",
    "Table (3) = none", "accuracy = 95", "D C G = |x"])
def test_a_sentence_is_none(prose):
    assert named(prose) == ""


def test_the_equation_s_number_stays_outside():
    ln = line("softmax(|x) = |y")
    ln.glyphs += line("(12)", x=300).glyphs
    got = dm._named_functions(ln.glyphs, lambda g: g.is_math)
    assert "".join(g.text for g in ln.glyphs if id(g) in got) == "softmax(x)=y"


def _page(*lines):
    return type(
        "P", (), {"page": 1, "rect": (0, 0, 612, 792), "lines": list(lines), "rules": [], "links": []})()


def _text(base):
    return line("a paragraph of some text that fills its column", base=base)


def test_a_formula_with_white_around_it_is_set_apart():
    """1705.02519 p4: the display fills its column, so it is neither indented nor centred"""
    f = line("rec(|u,|i) = |u + |i + |u + |i + |u", base=470)
    apart = _page(_text(512), _text(500), _text(488), f, _text(452), _text(440))
    close = _page(_text(506), _text(494), _text(482), f, _text(458), _text(446))
    for p in (apart, close):
        assert mmd._leading(p) == 12
    assert mmd._one_formula(f)
    assert mmd._set_apart(apart, f, 12) and not mmd._set_apart(close, f, 12)


def test_one_formula_is_no_sentence():
    assert not mmd._one_formula(_text(500))
    assert not mmd._one_formula(line("|x"))
    assert mmd._one_formula(line("|d(|S) = |v(|S) for all |S = |T"))


def _recs(*recs):
    return {"pages": [{"lines": [{"id": f"l{i}", "_i": i, "type": t, "text": x, "text_display": x,
                                  "region": {"top_left_x": a, "top_left_y": b, "width": w, "height": h}}
                                 for i, (t, x, a, b, w, h) in enumerate(recs)]}]}


def test_a_formula_with_its_number_is_a_display():
    r"""1205.5935 p89: `$a^i \rfloor a_j = \delta$` and `(119)` in a column of its own"""
    out = _recs(("equation_number", "(119)", 1823, 1427, 79, 35), ("text", "$a = b$ .", 1002, 1422, 175, 44),
                ("text", "It satisfies", 277, 1387, 154, 25))
    dm._numbered_formulas_are_displays(out)
    a, b, c = out["pages"][0]["lines"]
    assert (b["type"], b["text"]) == ("math", "\\[\na = b.\n\\]") and a["type"] == "equation_number" and c["type"] == "text"


@pytest.mark.parametrize("recs", [
    [("text", "(5)", 277, 100, 40, 35), ("text", "$a = b$", 340, 100, 175, 35), ("text", "a longer line", 277, 160, 1400, 35)],
    [("text", "(5)", 1800, 100, 40, 35), ("text", "$a$ is $b = c$", 340, 100, 175, 35)],
    [("text", "(5)", 1800, 100, 40, 35), ("text", "$a$", 340, 100, 175, 35)],
    [("text", "(5)", 1800, 100, 40, 35), ("text", "$a = b$", 340, 100, 175, 35), ("text", "so", 700, 100, 60, 35)]])
def test_a_list_s_number_a_sentence_and_a_table_row_stay_text(recs):
    out = _recs(*recs)
    dm._numbered_formulas_are_displays(out)
    assert {r["type"] for r in out["pages"][0]["lines"]} == {"text"}


def _italic(text, **k):
    """`line` with `/` in front of a letter for the text italic"""
    ln = line(text.replace("/", "*"), **k)
    for g in ln.glyphs:
        if g.fontname == BOLD:
            g.fontname = "A+NimbusRomNo9L-ReguItal"
    return ln


def test_two_italic_letters_are_a_product():
    r"""lib:265db6b0a169 p110 sets `F(x) = 1 + ax` in a text italic"""
    ln = _italic("/F(/x) = 1 + /a/x")
    assert len(dm._named_functions(ln.glyphs, lambda g: g.is_math)) == 9
    prose = _italic("/F(/x) = 1 /i/s so")
    assert not dm._named_functions(prose.glyphs, lambda g: g.is_math)


def test_a_row_that_cannot_be_built_stays_as_it_was(monkeypatch):
    """lib:265db6b0a169 p110's `{}_1F_0(a; _; x) = ..`, one bar of which is missing, came out as `1F0(a`"""
    from pdfreader import structure as S
    row = "Attention(*S,*V) = Softmax(*S)*V"
    assert [sp.kind for sp in line(row).spans] == ["math"]
    monkeypatch.setattr(S, "to_tex", lambda *a, **k: None)
    assert [sp.kind for sp in line(row).spans] != ["math"]


@pytest.mark.parametrize("letters, kinds", [(ROMAN, ["math"]), (ITALIC, ["math", "text", "math", "text"])])
def test_the_brackets_of_text_letters_are_the_formula_s(letters, kinds):
    """on a page with CM maths, `f(x)`: lib:265db6b0a169 p110 (text letters, text brackets) and 0864 p4 (CM letters)"""
    f, left, x, right = (dm.GlyphNode(id=c, page=1, rect=(k * 6, 0, k * 6 + 5, 10), text=c, cid=0, glyphname=None, fontname=fn,
                                      family=T.family_of(fn), size=10.0, tex=T.UNKNOWN, matrix=(1, 0, 0, 1, k * 6, 2), stream=k)
                         for k, (c, fn) in enumerate((("f", letters), ("(", ROMAN), ("x", letters), (")", ROMAN))))
    sp = dm.Span(id="s", kind="math", rect=(0, 0, 24, 10), glyphs=[f, left, x, right], rules=[])
    got = dm._text_punct_out_of_cm_maths([sp], type("L", (), {"cm_maths": True})())
    assert [q.kind for q in got] == kinds


def test_a_row_whose_formula_lacks_a_sign_stays_as_it_was(monkeypatch):
    """a minus lost on the way says something else than the print; pieces only read badly"""
    from pdfreader import structure as S
    row, built = "Attention(*S,*V) = Softmax(*S)*V", S.to_tex
    assert [sp.kind for sp in line(row).spans] == ["math"]
    monkeypatch.setattr(S, "to_tex", lambda *a, **k: (built(*a, **k) or "").replace("=", "") or None)
    assert [sp.kind for sp in line(row).spans] != ["math"]


@pytest.mark.parametrize("tex, lost", [
    (r"1 - \frac{x}{2}", []), (r"1\hspace{1.23em}\frac{x}{2}", ["-"]), (r"1 - \frac{x}{}", ["2"]), (r"1 - \frac{\mathrm{x}}{2}\,", [])])
def test_the_signs_a_formula_lacks(tex, lost):
    from pdfreader import structure as S
    row = [g for g in line("1-x2").glyphs if g.text.strip()]
    assert S.lost_signs(row, tex) == lost


@pytest.mark.parametrize("tokens, tex", [
    (["\u0338", "="], r"\neq"), (["\u02c6", "n"], r"\hat{n}"), (["\u21a6", "\\rightarrow"], r"\mapsto"), (["(cid:126)", "E"], "E")])
def test_a_sign_in_another_shape_is_not_lost(tokens, tex):
    """`x \\neq y` of ws2526ueb00 p2, `\\hat{n}` of lib:55414ef637fe p63, the arrow of 1001850 p219, 1411.5002 p52"""
    from pdfreader import structure as S
    row = line("a" * len(tokens)).glyphs
    for g, t in zip(row, tokens):
        g.text, g.tex = t, T.UNKNOWN if t[0] != "\\" else T.TexToken(t, "atom", None, "corpus")
    assert S.lost_signs(row, tex) == []


def test_a_relation_alone_between_commas_relates_nothing():
    """1803.09123 p3: rows of labels `{V!L,=,n}  {=,V!D,n}` under the formulas of a graph"""
    labels = line("{Vx,=,n} {=,Vx,n}")
    assert len(dm._listed(labels.glyphs)) == 2 and not dm._named_functions(labels.glyphs, lambda g: g.is_math)
    assert not mmd._one_formula(line("|V,=,|n,=,|V,|n"))
    for row in ("|f(|V,|n) = |a", "= |a,|b,|c"):
        assert not dm._listed(line(row).glyphs) and mmd._one_formula(line(row))


def test_a_numbered_line_of_code_is_no_display():
    """2303.03192 p7: `38        \\Phi_i = \\Phi_p - \\Phi_s;`"""
    code = line("|3|8 |a = |b - |c")
    assert mmd._one_formula(code)
    for g in code.glyphs[:2]:
        g.rect = (g.rect[0] - 30, g.rect[1], g.rect[2] - 30, g.rect[3])
    assert not mmd._one_formula(code)


@pytest.mark.parametrize("mark, gap, item", [("(|a)", 5, True), ("(|a)", 0, False), ("|4.", 5, True), ("|4.", 0, False)])
def test_an_item_of_a_list_is_no_display(mark, gap, item):
    """lib:6d90e8d27b8b p174: `(a)  (1 + t^2) x - t x = ..`; `(a)b = c` is a formula, and `4.5` a number"""
    row = line(mark + "|5|b = |c + |d").glyphs
    n = 2 if mark[-1] == "." else 3
    for g in row[:n]:
        g.rect = (g.rect[0] - gap, g.rect[1], g.rect[2] - gap, g.rect[3])
    assert dm._is_item(row) is item


def test_a_bracket_at_the_end_is_no_relation():
    assert dm._is_item(line("|0|1|2|v|2>").glyphs) and not dm._is_item(line("|f(|x) =").glyphs)


def _worded(*rows, left=100.0):
    """The rows under a paragraph and over another one, 18 pt apart from them and 15 from each other; what was found"""
    lines = [_text(548), _text(536), _text(524)]
    mine = [line(t, x=x, base=506 - 15 * k) for k, (x, t) in enumerate(rows)]
    lines += mine + [_text(mine[-1].glyphs[0].baseline - 18), _text(mine[-1].glyphs[0].baseline - 30)]
    p = _page(*lines)
    got = mmd._worded_displays(p, mmd._leading(p))
    return [p.lines.index(m) in got for m in mine], [i for i in got if p.lines[i] not in mine]


def test_rows_with_words_are_one_display():
    """2606.17642 p5: `Verify(a) \\equiv source-traceable(a)` over `\\wedge units-ok(a)`"""
    first, second = (140, "|V|(|a|,|b|) |= |s|r|c tr (|a|)"), (170, "|+ units ok (|a|)")
    assert _worded(first, second) == ([True, True], [])


def test_the_second_row_of_a_problem():
    """1805.01788 p4: `minimize ..` over `subject to ..`, whose words are its larger part"""
    assert _worded((140, "min |A|+|B|+|C|+|D"), (140, "subject to quality (|r|) |= |t")) == ([True, True], [])


def test_no_display_is():
    maths = "|a|+|b|+|c|=|d|+|e if |f"
    assert _worded((140, maths))[0] == [True]
    assert _worded((100, maths))[0] == [False]                                  # at the column's edge: a short paragraph
    assert _worded((140, "we know that |a|=|b holds here"))[0] == [False]        # mostly words
    assert _worded((140, "4 |a|+|b|+|c|=|d|+|e if |f"))[0] == [False]            # a numbered item
    assert _worded((140, "|a|b|c|d|e if |f"))[0] == [False]                      # no relation
    close = _page(_text(548), _text(536), _text(524), line(maths, x=140, base=512), _text(500), _text(488))
    assert not mmd._worded_displays(close, mmd._leading(close))                  # no white around it


def test_words_stand_in_the_formula_as_text():
    assert dm._worded_maths(line("if |a|=|b"), "unchanged") == r"$\text{if}\;a=b$"


def test_a_short_paragraph_of_maths_is_none():
    """lib:4859edad9294 p1287 `Let E = [a, b], and d(x, y) = |x - y|. Then ..`, `A ist invertierbar`"""
    assert _worded((140, "Let |E|=|a|+|b if |d|=|x|-|y|+|z"))[0] == [False]
    assert _worded((140, "with |E|=|a|+|b|+|d|-|x"))[0] == [False]
    assert _worded((140, "|d|=|a|+|b|-|c|=|e|+|f so |A is |b"))[0] == [False]
    assert _worded((140, "vcf(|x|,|l) = |c|+|d|+|e if |l|=|m"))[0] == [True]


def test_neighbouring_words_share_one_text():
    assert dm._worded_maths(line("|a|=|b so that |c|=|d"), "unchanged").count(r"\text{") == 1


def test_four_words_in_a_row_are_a_sentence():
    """1701.07696 p27: `z \\geq k - 3 as required. Indeed, we can write ..`"""
    assert _worded((140, "|a|+|b|-|c|=|d|+|e|-|f|+|g|+|h|=|k|+|l as required indeed we"))[0] == [False]
