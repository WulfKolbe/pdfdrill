r"""lib:58cb38b964dd p265 (held-out draw): three causes on one page.

- `\frac{\eta_R(\hat v_1^i \hat v_2^j)-..}{p^{1+e_0}v_1^{1+e_1}} \equiv
  \frac{..}{..}` reached the bar pass in many rows (scripts, bases, hats),
  so merging the one row nearest above and below each bar left fragments,
  and the second bar, whose row already straddled it, was dropped;
- `\frac{1}{(1-x^p)(1-x_2)}`: a lone upright `1` over maths is a fraction;
- `|\widehat{v}_1|`: the bar beside the hat is not under it.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
structure = pytest.importorskip("pdfreader.structure")
texmap = pytest.importorskip("pdfreader.texmap")


def _n(text, x0, x1, base, math=True, size=10.0):
    return SimpleNamespace(text=text, rect=(x0, base - 2, x1, base + 8),
                           baseline=base, is_math=math, size=size)


BAR = SimpleNamespace(rect=(260.7, 629.0, 377.0, 629.0))


def test_fragments_of_a_display_row_join_the_bar_row():
    # p265's first display row, as the grouper handed it over (baselines)
    row = [_n("v", 262, 267, 633.3), _n("p", 262, 267, 618.7),
           _n("v", 370, 375, 633.3)]
    hats = [_n("1", 268, 272, 630.6), _n("2", 280, 284, 630.6)]
    sups = [_n("1", 270, 274, 621.6), _n("+", 274, 280, 621.6),
            _n("e", 280, 284, 621.6, math=True)]
    groups = [row, hats, sups]
    dm._absorb_band(groups, 0, BAR, 9.96)
    assert groups[1] == [] and groups[2] == []
    assert len(groups[0]) == 8


def test_a_prose_line_near_the_bar_is_not_absorbed():
    row = [_n("v", 262, 267, 633.3), _n("p", 262, 267, 618.7)]
    prose = [_n(c, 262 + 5 * i, 267 + 5 * i, 638.0, math=False)
             for i, c in enumerate("thee")]  # 0.9 em above the bar
    groups = [row, prose]
    dm._absorb_band(groups, 0, BAR, 9.96)
    assert groups[1] == prose


def test_a_row_reaching_beyond_the_band_is_not_absorbed():
    row = [_n("v", 262, 267, 633.3)]
    far = [_n("1", 270, 274, 621.6), _n("x", 280, 284, 605.0)]
    groups = [row, far]
    dm._absorb_band(groups, 0, BAR, 9.96)
    assert groups[1] == far


def test_a_row_outside_the_bar_is_not_absorbed():
    row = [_n("v", 262, 267, 633.3)]
    beside = [_n("1", 100, 104, 621.6)]
    groups = [row, beside]
    dm._absorb_band(groups, 0, BAR, 9.96)
    assert groups[1] == beside


def test_a_full_size_row_a_line_away_is_not_absorbed():
    # lib:1a36bfe66b9c p154 page 3: `G_1(\tau) = -G_1(\tau).`, no word,
    # 1.43 em under a bar of the line above
    row = [_n("v", 262, 267, 633.3)]
    line = [_n("G", 262, 270, 614.7), _n("1", 270, 274, 612.0, size=7.0)]
    groups = [row, line]
    dm._absorb_band(groups, 0, BAR, 9.96)
    assert groups[1] == line


def test_a_small_fractions_band_is_its_own_size():
    # lib:cf848287cc59 p282: `\tfrac{1}{\sqrt2}`, 7 pt operands; the display
    # row above sits 1.03 em of the BODY size away and is not its fragment
    bar = SimpleNamespace(rect=(383.8, 527.3, 394.4, 527.3))
    row = [_n("1", 386, 390, 530.0, size=7.0), _n("2", 386, 390, 522.0, size=7.0),
           _n("|", 300, 303, 524.0), _n("ψ", 303, 309, 524.0)]
    above = [_n(c, 380 + 6 * i, 386 + 6 * i, 538.5) for i, c in enumerate("(U1)")]
    groups = [row, above]
    dm._absorb_band(groups, 0, bar, 10.9)
    assert groups[1] == above


def test_a_row_reaching_past_its_host_is_not_a_fragment():
    # lib:a9db7ec66ffd p2: a whole row 26 pt wider than the row it joined
    bar = SimpleNamespace(rect=(337.5, 352.4, 350.3, 353.4))
    row = [_n("1", 333, 337, 356.8, size=7.6), _n("v", 340, 344, 343.4),
           _n("x", 520, 524, 343.4)]
    wide = [_n("1", 307, 311, 358.3), _n("e", 340, 344, 358.3),
            _n("I", 525, 529, 358.3)]
    groups = [row, wide]
    dm._absorb_band(groups, 0, bar, 10.0)
    assert groups[1] == wide


def test_maths_letters_make_a_word_too():
    label = [_n(c, 100 + 4 * i, 104 + 4 * i, 300.0, math=True)
             for i, c in enumerate("vectors")]
    assert dm._has_word(label)


def test_a_fragment_may_start_where_the_bar_does():
    # p265's `\frac{\psi(..)-..}{..}` opens its display: the fragment
    # `\psi(..` starts at the bar's left end, 11 pt left of the row
    bar = SimpleNamespace(rect=(153.8, 443.8, 234.9, 443.8))
    row = [_n("1", 165, 169, 446.0, size=7.0), _n("p", 170, 175, 433.5),
           _n("t", 450, 459, 434.0)]
    psi = [_n("ψ", 154, 160, 448.0), _n("(", 160, 164, 448.0),
           _n("v", 170, 175, 448.0)]
    groups = [row, psi]
    dm._absorb_band(groups, 0, bar, 9.96)
    assert groups[1] == []


def test_an_operand_row_is_no_host():
    # sigma26-090 p27: the exponent's 6 pt denominators `(2r+1)(st-2)..`
    # were the bar's row; nothing of theirs lies on the other side
    bar = SimpleNamespace(rect=(230.2, 649.3, 299.1, 649.3))
    den = [_n(c, 231 + 4 * i, 235 + 4 * i, 644.2, size=6.0)
           for i, c in enumerate("(2r+1)(st")]
    num = [_n(c, 246 + 4 * i, 250 + 4 * i, 653.0, size=6.0)
           for i, c in enumerate("B(I+a,c)")]
    groups = [den, num]
    dm._absorb_band(groups, 0, bar, 10.9)
    assert groups[1] == num


def test_a_row_of_script_size_only_is_no_host():
    # the same exponent once its numerator and denominator were one row
    bar = SimpleNamespace(rect=(230.2, 649.3, 299.1, 649.3))
    row = ([_n(c, 231 + 4 * i, 235 + 4 * i, 644.2, size=6.0)
            for i, c in enumerate("(2r+1)")]
           + [_n(c, 246 + 4 * i, 250 + 4 * i, 653.0, size=6.0)
              for i, c in enumerate("B(I")])
    frag = [_n("^", 262, 266, 651.0, size=6.0), _n("2", 266, 269, 647.0,
                                                   size=6.0)]
    groups = [row, frag]
    dm._absorb_band(groups, 0, bar, 10.9)
    assert groups[1] == frag


# --- a number over maths ----------------------------------------------------
_K = [0]


def _g(text, x0, base, font, family, latex=None, w=5.0, size=10.0):
    _K[0] += 1
    tex = (texmap.TexToken(latex, "atom", None, "corpus") if latex
           else texmap.UNKNOWN)
    return dm.GlyphNode(
        id="k%d" % _K[0], page=1, rect=(x0, base - 2, x0 + w, base + size - 2),
        text=text, cid=0, glyphname=None, fontname=font, family=family,
        size=size, tex=tex, matrix=(size, 0, 0, size, x0, base))


def test_a_lone_digit_over_maths_is_a_fraction():
    bar = dm.RuleNode(id="r", page=1, rect=(361.2, 332.4, 431.4, 332.4))
    one = [_g("1", 393.0, 337.0, "X+CMR10", "text")]
    den = [_g("1", 362.0 + 7 * i, 323.0, "X+CMR10", "text") if c == "1" else
           _g(c, 362.0 + 7 * i, 323.0, "X+CMMI10", "math-italic", c)
           for i, c in enumerate("1x1x")]
    assert dm._rule_role(bar, one + den, 10.0, [bar],
                         page_width=430.0) == "fraction"


def test_a_digit_in_an_exponent_makes_a_fraction():
    # sigma26-090 p28's (6.2): `q^{-\frac{3L+Tr(M)+..}{4}}`, the 4 at 6 pt on
    # a 10.9 pt body (0.55). It was held a separator while the numerator
    # could not be read; it is read now. A `\tfrac`'s digit, at script size
    # 0.7 (lib:a9647f8e368f p267), stays one; a digit under half the body
    # does not make one.
    def role(digit_size):
        bar = dm.RuleNode(id="r", page=1, rect=(361.2, 332.4, 431.4, 332.4))
        one = [_g("1", 393.0, 337.0, "X+CMR10", "text", size=digit_size)]
        den = [_g("1", 362.0 + 7 * i, 323.0, "X+CMR10", "text") if c == "1"
               else _g(c, 362.0 + 7 * i, 323.0, "X+CMMI10", "math-italic", c)
               for i, c in enumerate("1x1x")]
        return dm._rule_role(bar, one + den, 10.0, [bar], page_width=430.0)
    assert role(7.0) == "fraction"
    assert role(5.5) == "fraction"
    assert role(4.0) != "fraction"


# --- the bar beside the hat -------------------------------------------------
def test_a_bar_beside_the_hat_is_not_under_it():
    # p265's `|\widehat{v}_1|`: the bar ends 0.1 pt before the hat begins,
    # its centre 0.01 pt inside the old 0.15 em margin
    def box(name, x0, x1, family, text):
        size, base = 9.96, 665.99
        return dm.GlyphNode(
            id="h%s" % name, page=1, rect=(x0, base, x1, base + size),
            text=text, cid=1, glyphname=name, fontname="T+CMMI10",
            family=family, size=size, tex=texmap.project(family, name),
            matrix=(size, 0, 0, size, x0, base))
    bar = box("bar", 467.44, 470.21, "math-symbol", "|")
    hat = box("hatwide", 470.31, 475.84, "math-extension", "^")
    v = box("v", 470.20, 475.03, "math-italic", "v")
    out = structure.to_tex([bar, hat, v])
    assert out is not None
    assert "\\widehat{v}" in out.replace(" ", "")
    assert "\\widehat{|" not in out.replace(" ", "")
