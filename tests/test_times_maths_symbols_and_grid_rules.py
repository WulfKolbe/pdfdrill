"""State 146's two worst pages of ours.

held-out lib:5ff8fa17ee85 p6 sets its maths in Times (mathptmx): `\\infty` in
URW's Adobe Symbol clone `StandardSymL`, `I^\\rhd` with latexsym's lasy. Both
answered UNKNOWN and every display read flat (0.2495, 2/21).

heldout2 eiii_2011 p38 is an Arial grid: its column rules and cell edges
attached to the header rows and made them formulas (0.2489)."""
import pytest

tm = pytest.importorskip("pdfreader.texmap")
dm = pytest.importorskip("pdfreader.docmodel_six")


@pytest.mark.parametrize("font,name,latex", [
    ("BBB+StandardSymL", "infinity", r"\infty"),
    ("X+StandardSymL-Slant_167", "alpha", r"\alpha"),
    ("X+SymbolMT", "partialdiff", r"\partial"),
    ("X+LASY7", "a3", r"\rhd"),
    ("X+LASY10", "a1", r"\lhd"),
])
def test_a_symbol_font_glyph_is_its_token(font, name, latex):
    assert tm.project(tm.family_of(font), name, -1, font).latex == latex


def test_a_text_font_letter_is_still_not_a_token():
    assert tm.project(tm.family_of("X+StandardSymL"), "a", -1, "X+NimbusRomNo9L-Regu").latex is None


class _R:
    def __init__(self, rect):
        self.rect = rect


def test_column_rules_and_the_cell_edge_between_them_are_the_grid():
    left, right = _R((308.9, 725.8, 309.6, 739.0)), _R((337.2, 725.8, 338.0, 739.0))
    edge = _R((309.6, 725.0, 337.2, 725.8))
    rules = [left, right, edge]
    assert dm._is_grid_rule(left, rules) and dm._is_grid_rule(edge, rules)


def test_a_fraction_bar_is_not_the_grid():
    bar = _R((100.0, 500.0, 130.0, 500.4))
    assert not dm._is_grid_rule(bar, [bar, _R((200.0, 490.0, 200.6, 510.0))])


st = pytest.importorskip("pdfreader.structure")


def _op(x, base, size=10.0, ch="+", latex="+"):
    return dm.GlyphNode(id="o%s" % x, page=1, rect=(x, base - 2, x + 5, base + 6), text=ch, cid=0,
                        glyphname="plus", fontname="X+Symbol", family="text", size=size,
                        tex=dm.TexToken(latex, "atom", None, "corpus"), matrix=(size, 0, 0, size, x, base))


def test_an_operator_on_the_baseline_beside_a_big_paren_is_not_a_bare_script():
    """lib:4333fb33b38b p51: a 12.9 pt parenthesis made the line size so large
    that `+` on the same baseline read `{}^{+}`."""
    g = _op(94.0, 328.7)
    sp = dm.Span(id="s", kind="math", rect=g.rect, glyphs=[g], line_size=12.9, line_size_plain=10.0)
    assert st.span_to_tex(sp) == "+"


def test_a_raised_marker_still_has_an_empty_base():
    g = _op(94.0, 332.5, size=7.0)
    sp = dm.Span(id="s", kind="math", rect=g.rect, glyphs=[g], line_size=10.0, line_size_plain=10.0)
    assert st.span_to_tex(sp) == "{}^{+}"


def test_an_mtpro2_punctuation_name_is_its_slot():
    """board lib:3c16fac66fdd p370: MT2SYT's `exclam` (slot 33) is cmsy's
    `\\rightarrow`; the list arrows read `$!$`."""
    assert tm.project("math-symbol", "exclam", 33, "SXVQWV+MT2SYT").latex == r"\rightarrow"


class _Bar:
    role = "fraction"

    def __init__(self, rect):
        self.rect = rect


def _part(x, base, size, ch="d"):
    g = _op(x, base, size=size, ch=ch, latex=ch)
    return g


def test_a_full_size_inline_fraction_is_a_dfrac():
    """lib:4333fb33b38b p51 prints `dV_{OC}/dT_{PV}` at the line's 10 pt; an
    inline `\\frac` drew its parts a step smaller."""
    bar = _Bar((100.0, 400.0, 130.0, 400.4))
    gl = [_part(102, 404, 10.0), _part(108, 403, 7.0, "O"), _part(102, 392, 10.0), _part(108, 391, 7.0, "P")]
    sp = dm.Span(id="s", kind="math", rect=(100, 390, 130, 412), glyphs=gl, rules=[bar],
                 line_size=12.9, line_size_plain=10.0)
    assert dm._display_size_fracs(r"+ \frac{dV_{OC}}{dT_{PV}} \cdot e^{\frac{a}{b}}", sp) \
        == r"+ \dfrac{dV_{OC}}{dT_{PV}} \cdot e^{\frac{a}{b}}"


def test_a_small_inline_fraction_stays_a_frac():
    bar = _Bar((100.0, 400.0, 110.0, 400.4))
    gl = [_part(102, 403, 7.0, "1"), _part(102, 394, 7.0, "2")]
    sp = dm.Span(id="s", kind="math", rect=(100, 392, 110, 410), glyphs=gl, rules=[bar],
                 line_size=10.0, line_size_plain=10.0)
    assert dm._display_size_fracs(r"\frac{1}{2}", sp) == r"\frac{1}{2}"


@pytest.mark.parametrize("font,name,code,latex", [
    ("AIFPII+MT2SYT", "D", 68, "="),
    ("AIFPII+MT2SYT", "C", 67, "+"),
    ("AIFOKJ+MT2MIT", "period", 46, "("),
    ("AIFOKJ+MT2MIT", "slash", 47, ")"),
    ("AIFOKK+MT2MIS", "ogonek", 29, r"\alpha"),
    ("AIFPII+MT2SYT", "NUL", 2, "-"),
    ("AIFPIJ+MT2EXA", "NUL", 6, r"\bigl("),
])
def test_mathtime_pro_2_slots_are_its_own_layout(font, name, code, latex):
    """held-out lib:2e7715ad935a p202 read `q \\mathcal{D} 5` for `q = 5`
    (the C route's table, pdf2mmd3 d821609)."""
    assert tm.project(tm.family_of(font), name, code, font).latex == latex


def test_a_mathtime_glyph_is_spelled_as_what_it_is():
    assert dm._spell_glyph("˛", "ogonek", 29, "AIFOKJ+MT2MIT") == "α"
    assert dm._spell_glyph("D", "D", 68, "AIFPII+MT2SYT") == "="


def test_a_letter_of_a_mathtime_font_is_still_a_letter():
    assert tm.project("math-italic", "q", 113, "AIFOKJ+MT2MIT").latex == "q"


def _row(x0, x1, base, size=10.0, step=5.0):
    return [_op(x, base, size=size, ch="a", latex="a") for x in
            [x0 + step * k for k in range(int((x1 - x0) / step))]]


def test_a_footnote_rule_is_no_fraction_bar():
    """heldout2 sigma26-082 p22: the footnote rule joined the last prose line
    and the footnotes into one maths line."""
    rule = _R((86.2, 86.2, 267.6, 86.6))
    prose = _row(86.2, 385.0, 96.0)
    note = _row(98.6, 458.0, 76.0, size=8.0)
    assert dm._is_footnote_rule(rule, prose, note)


def test_a_fraction_bar_under_its_numerator_is_no_footnote_rule():
    bar = _R((100.0, 300.0, 130.0, 300.4))
    num = _row(100.0, 130.0, 305.0) + _row(160.0, 200.0, 305.0)   # next numerator an em on
    den = _row(108.0, 122.0, 292.0)
    assert not dm._is_footnote_rule(bar, num, den)


def test_a_tfrac_flush_with_its_bar_is_no_footnote_rule():
    """lib:a9647f8e368f p267: `\\tfrac{(m+1)(m+2)}{2}`'s numerator starts flush
    with its bar and its row runs on into the next numerator; its denominator
    is the numerator's size, a footnote is smaller than the prose."""
    bar = _R((100.0, 300.0, 160.0, 300.4))
    num = _row(100.0, 160.0, 305.0, size=7.0) + _row(162.0, 220.0, 305.0, size=7.0)
    den = _row(126.0, 134.0, 294.0, size=7.0)
    assert not dm._is_footnote_rule(bar, num, den)


def test_an_underscore_in_text_is_escaped():
    """lib:53c1befd6df2 p231: `proportional_axes` in a code line stopped
    pdflatex ("Missing $ inserted"); the line was not measured."""
    gl = [dm.GlyphNode(id="u%d" % k, page=1, rect=(10 + 6 * k, 100, 15 + 6 * k, 108), text=ch, cid=0,
                       glyphname="underscore" if ch == "_" else ch, fontname="X+CourierStd",
                       family="text", size=10.0, tex=dm.TexToken(None, "unknown", None, "none"),
                       matrix=(10, 0, 0, 10, 10 + 6 * k, 100)) for k, ch in enumerate("a_b")]
    assert r"a\_b" in dm._run_text(gl)


@pytest.mark.parametrize("font", ["TPUHEW+LatinModernMath-Regular", "X+STIXTwoMath-Regular",
                                  "X+CambriaMath", "X+TeXGyreTermesMath-Regular"])
def test_an_opentype_maths_font_is_a_maths_family(font):
    """held-out Chats-5 p6 set its maths in LatinModernMath (CID, no glyph
    names); read as text, no maths was built (0.2690)."""
    assert tm.family_of(font) == "unicode-math"
    assert "unicode-math" in dm.MATH_FAMILIES


@pytest.mark.parametrize("font", ["X+DejaVuSerif", "X+Cambria", "X+LMRoman10-Regular"])
def test_a_text_font_of_the_same_designs_is_not(font):
    assert tm.family_of(font) != "unicode-math"


def test_a_unicode_maths_glyph_takes_its_token_from_its_character():
    assert dm._uni_name("\U0001d45b") == "u1D45B"
    assert tm.project("unicode-math", dm._uni_name("\U0001d45b"), -1, "X+LatinModernMath-Regular").latex == "n"
    assert tm.project("unicode-math", dm._uni_name("∑"), -1, "X+LatinModernMath-Regular").latex == r"\sum"


def test_a_letter_of_a_unicode_maths_font_is_a_figure_label():
    """held-out lib:6e29eb223a57 p8 labels its figure in Cambria Math; left to
    the region as drawing ink, the labels were dropped and the figure lost
    its `diagram` line."""
    g = _op(10.0, 100.0, ch="\U0001d472", latex="K")
    g.family = "unicode-math"
    assert dm._figure_label_glyph(g)
    arrow = _op(10.0, 100.0, ch="→", latex=r"\rightarrow")
    arrow.family = "unicode-math"
    assert not dm._figure_label_glyph(arrow)


def test_a_unicode_maths_sum_is_a_big_operator():
    """held-out Chats-5 p6: LatinModernMath sums came as atoms and their
    limits never stacked; as big operators they read `\\sum_{n=1}^{\\infty}`."""
    assert tm.project("unicode-math", "uni2211", -1, "X+LatinModernMath-Regular").kind == "bigop"
    assert tm.project("unicode-math", "uni222B", -1, "X+LatinModernMath-Regular").kind == "bigop"
    assert tm.project("text", "uni2211", -1, "X+SomeText").kind == "atom"


def test_a_nameless_sign_of_a_cid_font_takes_its_character():
    """lib:265db6b0a169 p110: SourceSansPro's minus (cid 1162, no glyph name)
    had no token, and a maths span wrote U+FFFD for it."""
    for ch in "-+=()":
        assert tm.project("text", dm._uni_name(ch), 1162, "X+SourceSansPro-Regular").latex is not None


@pytest.mark.parametrize("font,bold", [
    ("X+CMBR10", False), ("X+SFBMR10", False), ("X+SFBMO10", False), ("X+HFBR10", False),
    ("X+CMBRBX10", True), ("X+HFBRBX10", True), ("X+CMBX10", True), ("X+CMB10", True),
    ("X+CMBSY10", True), ("X+SFBX1000", True), ("X+SFBI1000", True), ("X+SFRB1000", True),
])
def test_cm_bright_regular_is_not_bold(font, bold):
    """held-out lib:4fe66a01e509 p335: `cm(b)\\d*` matched CMBR10 (CM Bright's
    regular) at `cmb`, and the body read `\\textbf` (1200 style findings)."""
    assert tm.is_bold(font) is bold


def test_a_unicode_maths_bracket_is_sized_by_its_ink():
    """held-out Chats-5 p6: LatinModernMath's tall brackets carry a plain `(`
    as ToUnicode; with `ink2` (pdf2mmd3 f2830b9) their height says the size."""
    g = _op(10.0, 100.0, ch="(", latex="(")
    g.family = "unicode-math"
    assert dm._sized_bracket(g, (0, 0, 5, 9.9)) is None
    assert dm._sized_bracket(g, (0, 0, 5, 18.0)).latex == r"\Bigl("
    g.tex = dm.TexToken(")", "atom", None, "unicode")
    assert dm._sized_bracket(g, (0, 0, 5, 24.0)).latex == r"\biggr)"
    cm = _op(10.0, 100.0, ch="(", latex="(")
    assert dm._sized_bracket(cm, (0, 0, 5, 24.0)) is None      # only unicode-math


def test_newpx_equalx_is_an_equals_sign():
    """held-out lib:840d3e7b6fef p242: newpx's `equalx` (font zplx, family
    text) had no character and no token; `X = {...}` printed U+FFFD."""
    assert tm.tex_name_char("equalx") == "="
    assert tm.project(tm.family_of("X+zplx-regular"), "equalx", 3, "X+zplx-regular").latex == "="


def test_the_tailed_arrow_of_a_monomorphism_is_read():
    """held-out lib:840d3e7b6fef p241: txsya's `arrowtailright` (code 26) in
    `m : X \\rightarrowtail Y` read as U+FFFD, twice, and the drill came out
    DEGRADED."""
    f = "SCMNAD+txsya"
    assert tm.project(tm.family_of(f), "arrowtailright", 26, f).latex == r"\rightarrowtail"


def test_the_two_epsilons_the_right_way_round():
    """cmmi's `epsilon1` (code 15) is the lunate \\epsilon, its `epsilon` (code
    34) \\varepsilon (held-out lib:6f8e6028000c p2, lib:45f88c7592a6 p159)."""
    f = "X+CMMI10"
    assert tm.project(tm.family_of(f), "epsilon1", 15, f).latex == r"\epsilon"
    assert tm.project(tm.family_of(f), "epsilon", 34, f).latex == r"\varepsilon"
    assert tm.tex_name_char("epsilon1") == "ϵ"
    assert tm._alphanumeric(0x1D700) == r"\varepsilon" and tm._alphanumeric(0x1D716) == r"\epsilon"
    assert tm._alphanumeric(0x1D711) == r"\varphi" and tm._alphanumeric(0x1D719) == r"\phi"


def _letter(x, base, ch, size):
    return dm.GlyphNode(id="L%s%s" % (ch, x), page=1, rect=(x, base - 0.2 * size, x + 0.5 * size, base + 0.7 * size),
                        text=ch, cid=0, glyphname=ch, fontname="X+Times-Roman", family="text", size=size,
                        tex=dm.TexToken(None, "unknown", None, "none"), matrix=(size, 0, 0, size, x, base))


def test_an_operator_name_set_as_a_script_label_is_upright_text():
    """held-out lib:55414ef637fe p63: Times `tan` at 6.97 pt, 1.5 pt under a
    9.96 pt `E`, is the label of E_tan, not the operator \\tan."""
    E = _letter(155.1, 362.24, "E", 9.96)
    E.rect = (155.1, 360.1, 161.8, 370.0)
    tan = [_letter(161.7 + 3.0 * i, 360.74, ch, 6.97) for i, ch in enumerate("tan")]
    for i, g in enumerate(tan):
        g.rect = (161.7 + 3.0 * i, 359.2, 161.7 + 3.0 * (i + 1), 366.2)
    out = dm._merge_operator_names([E] + tan)
    assert [g.tex.latex for g in out if g.text != "E"] == [r"\mathrm{tan}"]


def test_an_operator_name_with_its_argument_in_a_script_stays_an_operator():
    """`e^{\\sin x}`: the name has an argument on its own baseline."""
    e = _letter(100.0, 300.0, "e", 10.0)
    e.rect = (100.0, 298.0, 105.0, 307.0)
    sinx = [_letter(105.2 + 2.8 * i, 304.0, ch, 7.0) for i, ch in enumerate("sin")] + [_letter(115.0, 304.0, "x", 7.0)]
    for i, g in enumerate(sinx[:3]):
        g.rect = (105.2 + 2.8 * i, 302.6, 105.2 + 2.8 * (i + 1), 308.9)
    sinx[3].rect = (115.0, 302.6, 118.5, 308.9)
    out = dm._merge_operator_names([e] + sinx)
    assert r"\sin" in [g.tex.latex for g in out]


def test_a_nameless_greek_letter_of_a_text_face_is_maths():
    """held-out lib:265db6b0a169 p110: Γ and α in Source Sans (CID, no glyph
    name) were prose; a Greek letter is maths whatever font carries it."""
    g = dm.GlyphNode(id="g", page=1, rect=(0, 0, 6, 9), text="Γ", cid=3, glyphname=None,
                     fontname="X+SourceSansPro-Regular", family="text", size=10.9,
                     tex=dm.TexToken(None, "unknown", None, "none"), matrix=(10.9, 0, 0, 10.9, 0, 0))
    assert g.is_math and dm.glyph_latex(g) == r"\Gamma"
    a = dm.replace(g, text="α")
    assert a.is_math and dm.glyph_latex(a) == r"\alpha"
    assert not dm.replace(g, text="a").is_math


def _face_glyph(ch, x, font, family="text"):
    return dm.GlyphNode(id="f%s%s" % (ch, x), page=1, rect=(x, 0, x + 4, 9), text=ch, cid=0,
                        glyphname=None, fontname=font, family=family, size=10.9,
                        tex=dm.TexToken(ch if ch in "()" else None, "atom", None, "corpus"),
                        matrix=(10.9, 0, 0, 10.9, x, 0))


def test_a_text_face_bracket_beside_cm_maths_is_still_peeled():
    """0864 p4 (board 117): Nimbus brackets outside CM maths stay prose."""
    gl = [_face_glyph("α", 0, "CCCCCC+CMMI10", family="math-italic"),
          _face_glyph(")", 4, "DDDDDD+NimbusRomNo9L-Regu")]
    sp = dm.Span(id="s", kind="math", rect=(0, 0, 8, 9), glyphs=gl)
    line = type("L", (), {"cm_maths": True})()
    assert [s.kind for s in dm._text_punct_out_of_cm_maths([sp], line)] == ["math", "text"]


def test_a_one_letter_italic_operand_of_a_text_face_joins_its_maths():
    """held-out lib:265db6b0a169 p110: `\\Gamma(a + n)` in Source Sans kept
    `n)` in the prose; one italic letter right of a binary is its operand."""
    reg, it = "BBBBBB+SourceSansPro-Regular", "EEEEEE+SourceSansPro-SemiboldIt"
    gl = [_face_glyph("Γ", 100.0, reg), _face_glyph("(", 104.1, "AAAAAA+SourceSansPro-Semibold"),
          _face_glyph("a", 108.2, it), _face_glyph("+", 117.0, "CCCCCC+CMBX10", family="text-cm"),
          _face_glyph("n", 126.0, it), _face_glyph(")", 130.1, "AAAAAA+SourceSansPro-Semibold")]
    gl[3].tex = dm.TexToken("+", "atom", None, "corpus")
    line = dm.LineNode(id="L", page=1, rect=(100.0, 0, 134.1, 9), type="text", glyphs=gl, cm_maths=False)
    spans = dm._spans(line)
    assert [s.kind for s in spans] == ["math"], [(s.kind, [g.text for g in s.glyphs]) for s in spans]


def test_an_upright_article_after_a_relation_stays_prose():
    """`where $x =$ a constant`: the article is upright, not an operand."""
    rom = "FFFFFF+NimbusRomNo9L-Regu"
    gl = [_face_glyph("x", 100.0, "CCCCCC+CMMI10", family="math-italic"),
          _face_glyph("=", 107.0, "CCCCCC+CMR10", family="text-cm"), _face_glyph("a", 116.0, rom)]
    gl += [_face_glyph(ch, 124.0 + 4.2 * k, rom) for k, ch in enumerate("constant")]
    gl[1].tex = dm.TexToken("=", "atom", None, "corpus")
    line = dm.LineNode(id="L", page=1, rect=(100.0, 0, 158.0, 9), type="text", glyphs=gl, cm_maths=True)
    maths = [g.text for s in dm._spans(line) if s.kind == "math" for g in s.glyphs]
    assert "a" not in maths, maths


def test_a_maths_minus_needs_its_operand_and_a_hyphen_does_not():
    """held-out lib:265db6b0a169 p110: `1 + a - c,` kept `c,` in the prose."""
    minus = _face_glyph("−", 0, "VSHCUX+CMBSY10", family="math-symbol")
    assert dm._needs_a_right_operand(minus)
    named = _face_glyph("-", 0, "X+CMSY10", family="math-symbol")
    named.glyphname = "minus"
    assert dm._needs_a_right_operand(named)
    hyphen = _face_glyph("-", 0, "FFFFFF+NimbusRomNo9L-Regu")
    hyphen.glyphname = "hyphen"
    assert not dm._needs_a_right_operand(hyphen)


def test_a_prose_bracket_closing_over_same_face_maths_is_still_peeled():
    """held-out lib:14fad4621f70 p178: `(four in $d = 2$)` -- the `)` closes a
    prose bracket opened outside the maths, though `d` is in the same face."""
    tim, timi = "AAAAAA+NimbusRomNo9L-Regu", "BBBBBB+NimbusRomNo9L-ReguItal"
    gl = [_face_glyph("d", 0, timi), _face_glyph("=", 5, "CCCCCC+CMR10", family="text-cm"),
          _face_glyph("2", 10, tim), _face_glyph(")", 14, tim)]
    sp = dm.Span(id="s", kind="math", rect=(0, 0, 18, 9), glyphs=gl)
    line = type("L", (), {"cm_maths": True})()
    assert [s.kind for s in dm._text_punct_out_of_cm_maths([sp], line)] == ["math", "text"]


def test_a_text_face_digit_does_not_keep_a_sentence_period():
    """`$T_{e}$ .`: a subscript digit in the text face does not make the
    face's period the maths' own (19 pages of the three sets, 1a29d402)."""
    tim = "AAAAAA+NimbusRomNo9L-Regu"
    gl = [_face_glyph("T", 0, "CCCCCC+CMMI10", family="math-italic"), _face_glyph("1", 4, tim),
          _face_glyph(".", 8, tim)]
    sp = dm.Span(id="s", kind="math", rect=(0, 0, 12, 9), glyphs=gl)
    line = type("L", (), {"cm_maths": True})()
    assert [s.kind for s in dm._text_punct_out_of_cm_maths([sp], line)] == ["math", "text"]


def test_small_caps_letters_and_plain_letters_of_one_font_are_two_runs():
    """lib:8bf5276a308c p9: LinLibertineTI sets `calico_prefetch_group` in its
    `.sc` glyphs and `(pids` in its plain ones; the plain letters vetoed
    small caps for the whole span."""
    f = "AAAAAA+LinLibertineTI"
    word = [("c", "c.sc"), ("a", "a.sc"), ("l", "l.sc"), ("_", "underscore"), ("p", "p.sc")]
    gl = [_face_glyph(ch, 4.0 * k, f) for k, (ch, _) in enumerate(word)]
    for g, (_, n) in zip(gl, word):
        g.glyphname = n
    rest = [_face_glyph(ch, 30.0 + 4.0 * k, f) for k, ch in enumerate("pids")]
    for g in rest:
        g.glyphname = g.text
    sp = dm.Span(id="s", kind="text", rect=(0, 0, 46, 9), glyphs=gl + rest)
    out = dm.span_reading_text(sp)
    assert r"\textsc" in out and "pids" in out and out.index(r"\textsc") < out.index("pids"), out


def test_the_glyphs_of_a_word_are_its_rows():
    """lib:8bf5276a308c p9: an 8 pt algorithm line on a 9 pt page passed the
    size test for a band of scripts, and the tail `ts):` of `offsets):` went to
    the heading by stream order. Three tight text letters at near-body size
    are a word; what sits tight against them stays with them."""
    f = "AAAAAA+LinLibertineTI"
    gl = [_face_glyph(ch, 10.0 + 4.0 * k, f) for k, ch in enumerate("offsets")]
    for g in gl:
        g.size = 8.0
    words = dm._word_glyphs(gl, 9.0)
    assert all(id(g) in words for g in gl)
    small = [_face_glyph(ch, 10.0 + 3.0 * k, f) for k, ch in enumerate("even")]
    for g in small:
        g.size = 6.3                      # a script-size word (`(-1)^{even}`)
    assert not dm._word_glyphs(small, 9.0)


def test_the_solid_ams_triangles_are_read():
    """held-out lib:2d00cd5eafc2 p194: MSAM10 code 3, glyph `trianglerightsld`, a list bullet, read as (cid:3)."""
    f = "BCLPLB+MSAM10"
    assert tm.project(tm.family_of(f), "trianglerightsld", 3, f).latex == r"\blacktriangleright"


def test_txfonts_notbar_is_does_not_divide():
    """held-out lib:8ca48a6a4709 p130: `(q + 1) \\nmid n` set with txsyb `notbar`, read as (cid:3)."""
    f = "FLNKDF+txsyb"
    assert tm.project(tm.family_of(f), "notbar", 3, f).latex == r"\nmid"
