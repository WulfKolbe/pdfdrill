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
