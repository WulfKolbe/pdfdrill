r"""Three defects the ink judge found, each costing whole lines of a page.

Board-wide, 16 of our lines did not compile in the judge's snippet against
MathPix's 1, and a line that does not compile pairs no glyphs at all.

1. A COMMAND MUST END. `_merge_operator_names` collapses the upright letters of
   `\lg` into one glyph whose text IS the command; the letters after it are a
   separate run, so concatenation spelled `\lgcRn`. Measured on
   lib:c9daf79960c3 p68: `functor G : CA\lgcRn Ñ ...`, one of 6 lines on that
   page the judge could not set, costing 307 of its 1,703 glyphs.

2. PROSE IS NOT MATHS. The absorption rules pull a short letter run into a
   neighbouring maths span, right for a variable and wrong for a word. On
   lib:c57ac038ae5f p293 the line opens "are orthogonal" and came out
   `$\mathrm{are} \mathrm{o}$ rthogonal` -- a word split across two spans, with
   unbalanced maths behind it and 56 unpaired glyphs on that line.

3. A BAR IS A DELIMITER UNLESS THE PAGE SPACED IT. `\mid` is a relation and
   sets a thick space each side; the page prints `|x|=x` flush. On
   lib:4859edad9294 p1287 everything after the first bar shifted and 28 glyphs
   unpaired. Measured over 122 bar glyphs on the board: flush up to the 75th
   percentile (0.003 em), 0.278 and 0.518 em at the 90th and 100th, so the cut
   is 0.15 em.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

docmodel = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")


def _g(text, x0, x1, *, size=10.0, baseline=100.0, family="text-cm",
       name=None, latex=None, kind="atom"):
    tex = texmap.TexToken(latex, kind, None, "corpus") if latex else texmap.UNKNOWN
    return docmodel.GlyphNode(
        id="g%d" % int(x0 * 10), page=1, rect=(x0, baseline, x1, baseline + size),
        text=text, cid=0, glyphname=name, fontname="CMR10", family=family,
        size=size, tex=tex)


# ---- 1. a command must end -------------------------------------------

def test_a_command_glyph_is_separated_from_a_following_letter():
    # INSIDE MATHS the command is not wrapped, so a space is what ends it.
    out = docmodel._run_text([_g(r"\lg", 0, 12), _g("c", 12, 17), _g("R", 17, 23)],
                             maths_mode=True)
    assert r"\lgc" not in out
    assert out.startswith(r"\lg ")


def test_a_command_in_a_text_run_gets_its_maths_mode():
    # In a TEXT run the command needs `$...$` or pdflatex answers "Missing $
    # inserted" -- and the closing `$` ends the command, so no space is needed.
    out = docmodel._run_text([_g(r"\lg", 0, 12), _g("c", 12, 17)])
    assert out.startswith("$" + chr(92) + "lg$")
    assert r"\lgc" not in out


def test_a_command_before_a_non_letter_still_needs_no_space():
    out = docmodel._run_text([_g(r"\lg", 0, 12), _g("(", 12, 15)], maths_mode=True)
    assert out == r"\lg("


def test_two_ordinary_letters_are_not_separated():
    assert docmodel._run_text([_g("a", 0, 5), _g("b", 5, 10)]) == "ab"


# ---- 2. prose is not maths -------------------------------------------

def _span(kind, glyphs, line_size=10.0):
    xs = [g.rect[0] for g in glyphs] + [g.rect[2] for g in glyphs]
    return docmodel.Span(id="s", kind=kind, rect=(min(xs), 0, max(xs), 10),
                         glyphs=glyphs, line_size=line_size)


def test_a_span_of_upright_letters_is_retyped_as_text():
    sp = _span("math", [_g("a", 0, 5), _g("r", 5, 10), _g("e", 10, 15)])
    out = docmodel._prose_is_not_maths([sp])
    assert out[0].kind == "text"


def test_the_split_word_is_put_back_together():
    a = _span("math", [_g("a", 0, 5), _g("r", 5, 10), _g("e", 10, 15)])
    b = _span("text", [_g("o", 15.5, 20), _g("k", 20, 25)])
    out = docmodel._prose_is_not_maths([a, b])
    assert len(out) == 1 and [g.text for g in out[0].glyphs] == list("areok")


def test_a_span_with_scripts_stays_maths():
    # `\mathrm{Mod}_{\mathrm{Z}}` is upright throughout; its script is smaller.
    glyphs = [_g("M", 0, 7), _g("o", 7, 13), _g("d", 13, 19),
              _g("Z", 19, 23, size=7.0)]
    out = docmodel._prose_is_not_maths([_span("math", glyphs)])
    assert out[0].kind == "math"


def test_a_single_letter_span_stays_maths():
    out = docmodel._prose_is_not_maths([_span("math", [_g("x", 0, 5)])])
    assert out[0].kind == "math"


def test_a_span_holding_a_symbol_stays_maths():
    glyphs = [_g("a", 0, 5), _g("+", 5, 10, family="math-symbol", latex="+")]
    out = docmodel._prose_is_not_maths([_span("math", glyphs)])
    assert out[0].kind == "math"


# ---- 3. a bar is a delimiter when it has a MATE ----------------------
#
# This section pinned "flush means delimiter", which was the MECHANISM this
# commit used, not the intent. The intent was lib:4859edad9294 p1287's
# `|x| = x`, and it is kept below in the form the page actually has: a PAIR.
#
# Over the 441 gold display equations of the wzlxjtu corpus the lone-bar form
# cost 50 of them (202 reproduced -> 156, and 214 with pairing, against
# MathPix's 210): a conditional probability prints its bar flush too, so
# `p_{1|0}` came out `p_{1} |_{0}` — the bar taking the 0 as its own script.
# See tests/test_a_bar_is_a_delimiter_only_in_a_pair.py.

def _bar(x0, size=10.0, baseline=100.0):
    return _g("|", x0, x0 + 1.5, size=size, baseline=baseline,
              family="math-symbol", name="bar", latex=r"\mid", kind="atom")


def test_a_flush_PAIR_becomes_delimiters():
    r"""`|x| = x`, the line this rule was written for: 28 of its glyphs had
    failed to pair with the page while the reading said `$\mid x\mid = x$`."""
    gl = [_bar(0.0), _g("x", 1.5, 6.5, family="math-italic"), _bar(6.5),
          _g("=", 9.0, 14.0, family="math-symbol", latex="="),
          _g("x", 16.0, 21.0, family="math-italic")]
    docmodel._bar_by_its_pair(gl)
    assert [gl[0].tex.latex, gl[2].tex.latex] == ["|", "|"]


def test_a_flush_bar_with_no_mate_stays_a_relation():
    r"""`\{x \in \mathbb{R} \mid x \geq 0\}` on that same page: flush, and a
    relation. Spacing cannot tell the two apart, and pairing can."""
    gl = [_g("x", 0, 5, family="math-italic"), _bar(5.0),
          _g("x", 6.5, 11.5, family="math-italic")]
    docmodel._bar_by_its_pair(gl)
    assert gl[1].tex.latex == r"\mid"


def test_a_spaced_bar_stays_a_relation():
    gl = [_g("x", 0, 5, family="math-italic"), _bar(9.0),
          _g("y", 14.0, 19.0, family="math-italic"), _bar(24.0)]
    docmodel._bar_by_its_pair(gl)
    assert gl[1].tex.latex == r"\mid"


def test_a_bar_with_no_neighbour_is_left_alone():
    gl = [_bar(5.0)]
    docmodel._bar_by_its_pair(gl)
    assert gl[0].tex.latex == r"\mid"


# ---- 4. a deferred maths span keeps its delimiter pairs together -------

def test_an_untypeable_maths_span_is_one_maths_group():
    r"""`\bigl[` must meet its `\bigr]` inside the SAME group.

    A maths span `span_latex` cannot express falls back to its characters. In a
    text run those land outside maths mode ("Missing $ inserted", 13 of the
    board's 14 non-compiling lines); wrapped one command at a time,
    `3\bigl[-11/2\bigr]` became `3$\bigl[$-11/2$\bigr]$` and the pair was
    broken. One group round the whole span is what keeps them together.
    """
    glyphs = [_g("3", 0, 5, family="math-symbol"),
              _g(r"\bigl[", 5, 11, family="math-symbol", name="bracketleftbig",
                 latex=r"\bigl[", kind="delimiter"),
              _g("1", 11, 16, family="math-symbol"),
              _g(r"\bigr]", 16, 22, family="math-symbol", name="bracketrightbig",
                 latex=r"\bigr]", kind="delimiter")]
    sp = _span("math", glyphs)
    out = docmodel.span_reading_text(sp)
    assert out.startswith("$") and out.endswith("$"), out
    assert out.count("$") == 2, out
    assert r"\bigl[" in out and r"\bigr]" in out


def test_an_italic_log_is_letters_not_the_operator():
    # 1805.01788 p3 (board 115): `log_2` set in LinLibertineI, not roman
    def it(t, x0, x1):
        g = _g(t, x0, x1)
        g.fontname = "GMLQBI+LinLibertineI"
        return g
    roman = docmodel._merge_operator_names([_g("l", 0, 2), _g("o", 2, 6), _g("g", 6, 10)])
    assert [g.text for g in roman] == [r"\log"]
    italic = docmodel._merge_operator_names([it("l", 0, 2), it("o", 2, 6), it("g", 6, 10)])
    assert [g.text for g in italic] == ["l", "o", "g"]


def test_an_ocr_layer_page_is_recognised():
    # board 116: BH1 p113 (invisible text) and lib:025faeafae2f p153 (visible
    # Courier under a full-page image) are OCR layers; a born page is not
    from pdfdrill_pdfminer.layout import LTImage

    def image(x0, y0, x1, y1):
        im = LTImage.__new__(LTImage)
        im.x0, im.y0, im.x1, im.y1 = x0, y0, x1, y1
        return im
    glyphs = [_g("a", 0, 5)]
    page = (0.0, 0.0, 600.0, 800.0)
    assert docmodel._ocr_layer_page(glyphs, 1, [], page)
    scan = image(0, 0, 600, 790)
    assert docmodel._ocr_layer_page(glyphs, 0, [scan], page)
    assert not docmodel._ocr_layer_page(glyphs, 0, [image(100, 100, 300, 300)], page)
    assert not docmodel._ocr_layer_page([], 0, [scan], page)


def test_a_literal_brace_in_text_is_escaped():
    # BH3 p91 (board 116): an OCR `{(511), ...))` opened a group that never
    # closed, and the judge could not set the line
    assert docmodel._run_text([_g("{", 0, 3), _g("a", 3, 6)]) == r"\{a"
    assert docmodel._run_text([_g("}", 0, 3)]) == r"\}"
    # a projected command is not a single character and is left alone
    assert docmodel._run_text([_g(r"\{", 0, 3)]) != r"\\{"


def _ocr(t, x0, base, size=7.2):
    g = _g(t, x0, x0 + 0.6 * size, size=size, baseline=base)
    g.matrix = (size, 0, 0, size, x0, base)
    return g


def test_an_ocr_word_is_never_a_text_superscript():
    # lib:025faeafae2f p153 (board 116): a smaller, raised OCR word read as
    # `\textsuperscript{first}`; on a typeset page the same shape is a TM
    words = [_ocr(c, 10 + 6 * i, 700, size=9.5) for i, c in enumerate("then")]
    raised = [_ocr(c, 40 + 4 * i, 703, size=6.0) for i, c in enumerate("first")]
    line = docmodel.LineNode(id="l", page=1, rect=(10, 698, 70, 712), type="text",
                             glyphs=words + raised)
    assert "textsuperscript" in docmodel._text_with_superscripts(words + raised)
    line.ocr = True
    spans = docmodel._spans(line)
    assert all(sp.ocr for sp in spans)
    assert "textsuperscript" not in "".join(docmodel.span_reading_text(sp) for sp in spans)


def test_a_text_cut_big_operator_is_raised_like_the_sum():
    # lib:b21e554b9232 p201 (board 117): inline `\bigcap`, 0.750 em
    assert docmodel._bigop_raise("intersectiontext") == docmodel._bigop_raise("summationtext")
    assert docmodel._bigop_raise("uniontext") == 0.75
    assert docmodel._bigop_raise("integraltext") == 0.0


def test_text_face_brackets_leave_cm_maths():
    # 0864 p4 (board 117): `$\alpha<1$),` with Nimbus `)` and `,`
    a = _g("α", 0, 6, family="math-italic")
    a.fontname = "QRZTCD+CMMI10"
    lt = _g("<", 7, 13, family="math-italic")
    lt.fontname = "QRZTCD+CMMI10"
    one = _g("1", 14, 19, family="text-cm")
    paren = _g(")", 19, 22, family="text")
    paren.fontname = "QJPAJY+NimbusRomNo9L-Regu"
    sp = docmodel.Span(id="s", kind="math", rect=(0, 100, 22, 110), glyphs=[a, lt, one, paren])
    line = docmodel.LineNode(id="l", page=1, rect=(0, 100, 22, 110), type="text",
                             glyphs=[a, lt, one, paren])
    assert docmodel._text_punct_out_of_cm_maths([sp], line) == [sp]   # not a CM page
    line.cm_maths = True
    got = docmodel._text_punct_out_of_cm_maths([sp], line)
    assert [s.kind for s in got] == ["math", "text"]
    assert [g.text for g in got[1].glyphs] == [")"]


def test_a_text_fonts_tab_is_whitespace():
    # BH1 p113 (board 116): the OCR layer's tabs came out U+FFFD
    tab = _g("(cid:9)", 0, 3)
    assert docmodel._glyph_text(tab) == " "
    sym = _g("(cid:9)", 0, 3, family="math-symbol")
    assert docmodel._glyph_text(sym) != " "


def test_a_script_size_glyph_on_the_baseline_is_scriptstyle():
    # lib:c9daf79960c3 p68 (board 117): an 8 pt `k` 0.61 pt off a 12 pt
    # arrow's baseline is set on it, not raised as `^{k}`
    from pdfreader import structure

    def glyph(t, x0, x1, base, size, font, fam, latex):
        g = _g(t, x0, x1, size=size, baseline=base, family=fam, latex=latex)
        g.fontname, g.matrix = font, (size, 0, 0, size, x0, base)
        return g
    arrow = glyph("→", 236.1, 247.8, 241.06, 11.96, "X+TeX-matha12", "math-symbol", r"\rightarrow")
    k = glyph("k", 247.8, 252.2, 241.67, 7.97, "Y+LMMathItalic8-Regular", "math-italic", "k")
    assert structure.to_tex([arrow, k], []) == r"\rightarrow{\scriptstyle k}"
    # a real superscript, 0.4 em up, stays a superscript
    k2 = glyph("k", 247.8, 252.2, 245.9, 7.97, "Y+LMMathItalic8-Regular", "math-italic", "k")
    assert structure.to_tex([arrow, k2], []) == r"\rightarrow^{k}"


def test_an_upright_bold_letter_in_maths_is_mathbf():
    # lib:c9daf79960c3 p68 (board 117): `\underline{Map}_{\mathbf Z}`
    z = _g("Z", 0, 6, family="text-cm")
    z.fontname = "CMIKWJ+LMRoman8-Bold"
    assert docmodel.glyph_latex(z) == r"\mathbf{Z}"
    m = _g("M", 0, 6, family="text-cm")
    m.fontname = "ZWUQRK+LMRoman12-Regular"
    assert docmodel.glyph_latex(m) == r"\mathrm{M}"


def test_a_bold_italic_letter_in_maths_is_boldsymbol():
    # fncom-16-1078150 p3: `e_{i}` from a bold-italic text face; as a bare
    # letter it lost its weight, as \mathbf its slope
    e = _g("e", 0, 6, family="text-cm")
    e.fontname = "AAAAAA+MinionPro-BoldIt"
    assert docmodel.glyph_latex(e) == r"\boldsymbol{e}"
    x = _g("x", 0, 6, family="text-cm")
    x.fontname = "AAAAAA+MinionPro-It"
    assert docmodel.glyph_latex(x) == "x"


def test_a_rule_hanging_under_a_fitting_word_is_an_underline():
    # lib:c9daf79960c3 p68: the rule 3.72 pt under `Map`, the next line's
    # baseline 12.17 pt below it
    word = [_g(c, x0, x0 + w, baseline=317.73, size=12.0)
            for c, x0, w in (("M", 336.3, 10.7), ("a", 347.0, 5.8), ("p", 352.8, 6.5))]
    # the line runs on either side of the word, as it does on the page
    word += [_g(c, x0, x0 + 6, baseline=317.73, size=12.0)
             for c, x0 in (("A", 310.0), ("y", 320.0), ("(", 365.8), ("M", 370.4))]
    for g in word:
        g.matrix = (12.0, 0, 0, 12.0, g.rect[0], 317.73)
    below = [_g(c, x0, x0 + 6, baseline=301.84, size=12.0) for c, x0 in (("e", 340.0), ("M", 346.0))]
    for g in below:
        g.matrix = (12.0, 0, 0, 12.0, g.rect[0], 301.84)
    rule = docmodel.RuleNode(id="r", page=1, rect=(336.26, 314.01, 359.34, 314.01))
    assert docmodel._rule_role(rule, word + below, 12.0) == "underline"
    # the same rule 1.2 em over its word is not an underline
    high = docmodel.RuleNode(id="h", page=1, rect=(336.26, 303.3, 359.34, 303.3))
    assert docmodel._rule_role(high, word, 12.0) != "underline"


def test_a_script_size_bar_belongs_to_its_superscript():
    # lib:382635c9325b p3: `\mathbb{Z}^{|V|+2g}`, the bars in CMSY7 at the
    # exponent's 6.97 pt on its baseline. Every delimiter counted as a base,
    # and the exponent split: `\mathbb{Z}|^{V} |^{+2g}`.
    from pdfreader import structure

    def glyph(t, x0, x1, base, size, font, fam, latex):
        g = _g(t, x0, x1, size=size, baseline=base, family=fam, latex=latex)
        g.fontname, g.matrix = font, (size, 0, 0, size, x0, base)
        return g
    z = glyph("Z", 249.0, 255.0, 258.36, 8.97, "X+MSBM10", "ams-symbol", r"\mathbb{Z}")
    sup = [glyph("|", 255.0, 257.4, 262.17, 6.97, "Y+CMSY7", "math-symbol", "|"),
           glyph("V", 257.0, 261.3, 262.17, 6.97, "Z+CMMI7", "math-italic", "V"),
           glyph("|", 262.2, 264.5, 262.17, 6.97, "Y+CMSY7", "math-symbol", "|")]
    for g in sup[::2]:
        g.tex = type(g.tex)("|", "delimiter", None, "corpus")
    tex = structure.to_tex([z] + sup, [])
    assert tex.replace(" ", "") == r"\mathbb{Z}^{|V|}", tex


def test_a_second_level_prime_belongs_to_the_script_it_touches():
    # heldout2 lib:1ba511ec5a58 p133: `\mathbf{W}_{n'}^{t}`, the prime in
    # CMSY5 against a CMMI7 `n`, starting where the `n` ends, 0.47 pt below
    # the `W`'s baseline; the `t` stands over the `n`. Read as `t_{\prime}`
    # (last in x) or as the `W`'s own superscript.
    from pdfreader import structure

    def glyph(t, x0, x1, base, size, font, fam, latex):
        g = _g(t, x0, x1, size=size, baseline=base, family=fam, latex=latex)
        g.fontname, g.matrix = font, (size, 0, 0, size, x0, base)
        return g
    w = glyph("W", 262.9, 274.8, 460.95, 9.96, "X+CMBX10", "text-cm", r"\mathbf{W}")
    n = glyph("n", 274.8, 279.7, 458.49, 6.97, "Y+CMMI7", "math-italic", "n")
    t = glyph("t", 274.9, 277.9, 465.07, 6.97, "Y+CMMI7", "math-italic", "t")
    pr = glyph("′", 279.7, 281.9, 460.48, 4.98, "Z+CMSY5", "math-symbol", r"\prime")
    tex = structure.to_tex([w, n, t, pr], []).replace(" ", "")
    assert tex == r"\mathbf{W}_{n^{\prime}}^{t}", tex
    tex = structure.to_tex([w, n, pr], []).replace(" ", "")
    assert tex == r"\mathbf{W}_{n^{\prime}}", tex


def test_an_italic_letter_flanked_by_maths_is_maths():
    # held-out lib:840d3e7b6fef p242: `the function $\ulcorner$ \textit{m}
    # $\urcorner$ of`, a Times-Italic `m` between two maths glyphs with a
    # medium space either side: wider than kerning, under the line's word
    # space. Maths on both sides within one formula: it is the formula's.
    def word(txt, x):
        out = []
        for c in txt:
            g = _g(c, x, x + 4.0, family="text")
            g.fontname = "AAAAAA+Times-Roman"
            out.append(g)
            x += 4.2
        return out, x

    def line(italic):
        gl, x = word("the", 100.0)
        more, x = word("function", x + 3.0)
        gl += more
        lc = _g("⌜", x + 3.0, x + 7.0, family="math-symbol", latex=r"\ulcorner")
        m = _g("m", x + 8.0, x + 14.0, family="text")
        m.fontname = "AAAAAA+Times-" + ("Italic" if italic else "Roman")
        rc = _g("⌝", x + 15.0, x + 19.0, family="math-symbol", latex=r"\urcorner")
        tail, _ = word("of", x + 24.0)
        gl += [lc, m, rc] + tail
        return docmodel.LineNode(id="l", page=1, rect=(100.0, 100.0, x + 40.0, 110.0),
                                 type="text", glyphs=gl, rules=[])
    spans = [(sp.kind, "".join(g.text for g in sp.glyphs)) for sp in line(True).spans]
    assert ("math", "⌜m⌝") in spans, spans
    # an upright letter between them stays the prose's
    spans = [(sp.kind, "".join(g.text for g in sp.glyphs)) for sp in line(False).spans]
    assert ("math", "⌜m⌝") not in spans, spans


def test_a_display_of_maths_glyphs_alone_is_no_footnote():
    # held-out lib:2e7715ad935a p202: the page ends with the display
    # `f = (2q, 3\binom{q}{2}, ..)`, every glyph a maths one, so its text
    # size measured 0 and passed for "smaller than body": a footnote, kept
    # out of the splice. Unmeasured is not small.
    from pdfreader import project_mmd as mmd

    def row(y, text, family="text"):
        gl = [_g(c, 100.0 + 6 * k, 105.0 + 6 * k, baseline=y, family=family) for k, c in enumerate(text)]
        return docmodel.LineNode(id="l%d" % y, page=1, rect=(100.0, y, 100.0 + 6 * len(text), y + 10.0),
                                 type="text", glyphs=gl, rules=[])
    body = [row(700.0 - 20 * k, "words of the body") for k in range(6)]
    maths = row(560.0, "f=2q", family="math-italic")
    small = row(540.0, "a footnote")
    for g in small.glyphs:
        g.size = 8.0
    p = docmodel.PageNode(page=1, rect=(0.0, 0.0, 612.0, 792.0), lines=body + [maths, small])
    got = mmd._footnote_lines([p], set())
    assert (1, 6) not in got, got        # the display
    assert (1, 7) in got, got            # a real footnote still is one


def test_a_full_size_fraction_makes_a_display_wherever_it_starts():
    # held-out lib:7e9f02b4f39f p287: a line of maths wider than its text
    # block, so neither indented nor centred, setting `\frac{..}{..}` with
    # numerator and denominator at the line's size. Written inline, its
    # fractions came out text-size (12 rule findings).
    from pdfreader import project_mmd as mmd
    num = [_g(c, 100.0 + 6 * k, 105.0 + 6 * k, baseline=112.0, family="math-italic") for k, c in enumerate("ab")]
    den = [_g(c, 100.0 + 6 * k, 105.0 + 6 * k, baseline=96.0, family="math-italic") for k, c in enumerate("cd")]
    eq = _g("=", 115.0, 121.0, baseline=104.0, family="text-cm")
    rule = docmodel.RuleNode(id="r", page=1, rect=(100.0, 107.0, 112.0, 107.5), role="fraction")
    ln = docmodel.LineNode(id="l", page=1, rect=(100.0, 96.0, 121.0, 122.0), type="formula",
                           glyphs=num + den + [eq], rules=[rule])
    assert mmd._display_size_fraction(ln, 10.0)
    for g in num + den:
        g.size = 7.0                      # a \tfrac: not a display's
    assert not mmd._display_size_fraction(ln, 10.0)


def test_a_one_em_gutter_is_found_in_rows_merged_across_it():
    # held-out s42256-022-00556-7 p2: columns 9.9 pt apart in 8.97 pt type;
    # every body row came merged across the gutter, and at a 1.5 em
    # threshold none voted for the right column's edge (inkdrill-11).
    def merged_row(y, font="AAAAAA+Times-Roman"):
        gl = []
        for x0 in (40.0, 279.0 + 9.9):       # left column ends at 279.0
            for k in range(40):
                g = _g("a", x0 + 6.0 * k, x0 + 6.0 * k + 5.0, size=8.97, baseline=y, family="text")
                g.fontname = font
                gl.append(g)
        return gl
    rows = [merged_row(700.0 - 11 * k) for k in range(20)]
    edge = docmodel._column_edge(rows, (0.0, 0.0, 595.0, 791.0))
    assert edge is not None and 279.0 <= edge <= 289.0, edge
    # a monospace row's run of spaces is no gutter (board RE4B-DE p559's hex dump)
    mono = [merged_row(700.0 - 11 * k, "AAAAAA+CourierNewPSMT") for k in range(20)]
    assert docmodel._column_edge(mono, (0.0, 0.0, 595.0, 791.0)) is None


def test_a_row_with_citation_superscripts_is_cut_at_its_gutter():
    # held-out s42256-022-00556-7 p2: `problem13, using regularization` |
    # `on the basis of ..`, a 9.9 pt gutter, and superscripts leaving gaps of
    # a few tenths; the median gap fell on the gutter and the row stayed whole.
    def word_run(text, x, size=8.2, base=423.6):
        out = []
        for c in text:
            g = _g(c, x, x + 4.0, size=size, baseline=base, family="text")
            g.fontname = "AAAAAA+Times-Roman"
            out.append(g)
            x += 4.0
        return out, x
    left, x = word_run("problem ", 40.0)
    sup = _g("1", x + 0.4, x + 2.4, size=4.9, baseline=427.1, family="text")
    more, x = word_run(" using regularization ", x + 2.4)    # flush: one small gap only
    right, _ = word_run("on the basis of these mechanisms", x + 9.9)
    row = left + [sup] + more + right
    out = docmodel._split_at_columns([row], x + 5.0)
    assert len(out) == 2, [("".join(g.text for g in p))[:20] for p in out]


def test_a_slash_struck_through_a_relation_negates_it():
    # held-out ws2526ueb00 p2: CMMI12's `slash` drawn wholly inside CMSY10's
    # `\in` (346.5..352.3 within 345.1..353.0): `\notin`, not `\in\!/`.
    from pdfreader import structure
    x = _g("x", 335.0, 341.0, size=12.0, baseline=651.5, family="math-italic", latex="x")
    el = _g("∈", 345.1, 353.0, size=12.0, baseline=651.5, family="math-symbol", name="element", latex=r"\in")
    sl = _g("/", 346.5, 352.3, size=12.0, baseline=651.5, family="math-italic", name="slash", latex="/")
    y = _g("Y", 356.0, 363.0, size=12.0, baseline=651.5, family="math-italic", latex="Y")
    assert structure.to_tex([x, el, sl, y], []).replace(" ", "") == r"x\notinY"
    # a division slash beside a relation is left alone
    sl2 = _g("/", 354.0, 358.0, size=12.0, baseline=651.5, family="math-italic", name="slash", latex="/")
    assert r"\notin" not in structure.to_tex([x, el, sl2, y], [])


_EXTRACT_1184 = Path.home() / "drillgroup/work/heldout156/lib_1184a1a2e3b8-p0290/lib_1184a1a2e3b8-p0290.pdf"


@pytest.mark.skipif(not _EXTRACT_1184.is_file(), reason="held-out extract not present")
def test_a_hung_big_delimiter_rejoins_its_own_display():
    # held-out lib:1184a1a2e3b8 p290: `G(P) = \prod_{..} \Biggl( \frac{1}{p_i}
    # \Biggr)^{P_ij}`; the furniture row `\Biggl( \Biggr)` (origin 570.9) went
    # to the prose line above (584.1) by its raw origin, not to its display
    # (556.9); hung by its raise it stands at 553.8.
    pn = docmodel.build(str(_EXTRACT_1184), [1])[0]
    texts = [" ".join(docmodel.span_reading_text(sp) for sp in ln.spans) for ln in pn.lines]
    prose = next(t for t in texts if t.startswith("gamma-diversities"))
    assert "Biggl" not in prose, prose
    assert any("\\Biggl( \\frac{1}{p_{i}} \\Biggr)" in t for t in texts)


def test_maths_and_words_alternating_more_than_twice_is_one_display():
    # held-out DKT05 p4: `$\sigma_k = \{x \mid x = \sum ..$ with $\alpha^i
    # \geq 0$ and $\sum .. = 1\}.$`: three maths runs, two short words.
    t = r"$a = \sum x$ with $b \geq 0$ and $c = 1.$"
    assert docmodel._MATHS_WORDS_RUN.match(t)
    assert not docmodel._MATHS_WORDS_RUN.match(r"$a$ and $b$")          # the two-run case
    assert not docmodel._MATHS_WORDS_RUN.match(r"$a$ is not what we said about $b$ and $c$")


def test_one_glyph_mapped_to_a_repeated_maths_letter_is_one_letter():
    # held-out s42256-022-00556-7 p2: STIX Two Math's calligraphic O (one
    # glyph, 6 pt wide) maps to `𝒪𝒪` in its ToUnicode; read
    # `\mathcal{O}\mathcal{O}` (inkdrill-11).
    assert docmodel._spell_glyph("\U0001d4aa\U0001d4aa", None) == "\U0001d4aa"
    assert docmodel._spell_glyph("ff", None) == "ff"                 # a ligature's letters stay
    assert docmodel._spell_glyph("\U0001d400\U0001d401", None) == "\U0001d400\U0001d401"


def test_an_upright_sans_letter_in_maths_is_mathsf():
    # held-out lib:45f88c7592a6 p159 (cmss8/10) and lib:26f20cb8f3e8 p38
    # (CMSS12): Computer Modern Sans letters in maths were `\mathrm`.
    g = _g("T", 0, 6, family="text-cm")
    g.fontname = "AAAAAA+CMSS10"
    assert docmodel.glyph_latex(g) == r"\mathsf{T}"
    g.fontname = "AAAAAA+CMR10"
    assert docmodel.glyph_latex(g) == r"\mathrm{T}"


def test_a_cm_sans_word_in_maths_is_mathsf():
    # held-out lib:26f20cb8f3e8 p38: `Y : \mathcal{C}^o \to \mathsf{Fun}(..)`
    # with `Fun` in CMSS12; written `\text{Fun}`, set in roman.
    from pdfreader import structure

    def run(font):
        gl = []
        for k, c in enumerate("Fun"):
            g = _g(c, 100.0 + 5.0 * k, 104.5 + 5.0 * k, family="text")
            g.fontname = font
            gl.append(g)
        return [x.tex.latex for x in structure._merge_operator_runs(gl)]
    assert run("AAAAAA+CMSS12") == [r"\mathsf{Fun}"]
    # Helvetica stays the document's own face (a conference paper, p1)
    assert run("AAAAAA+Helvetica") != [r"\mathsf{Fun}"]
