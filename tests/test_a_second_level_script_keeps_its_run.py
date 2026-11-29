"""A second-level script near the row keeps the rest of its own run.

lib:bdac87f1694c p50 sets `\\delta_{N_i g_L g g_L^{-1}, N_i}`: the second-level
`L` lands near the row's baseline and joins the script before it by size; the
glyph after it, of its own size and level, was refused, and the display with
it. It belongs to the same script.
"""
from pdfreader import structure
from test_structure import g


def _row(last):
    return [g("delta", 10, 100, 0), g("g", 7, 97, 6), g("L", 5, 99.8, 10), last]


def test_the_glyph_after_a_second_level_script_joins_it():
    tex = structure.to_tex(_row(g("one", 5, 99.8, 13, family="roman", text="1")))
    assert tex is not None
    assert tex.startswith(r"\delta_{g^{L")


def test_a_glyph_of_another_size_is_still_refused():
    assert structure.to_tex(_row(g("one", 6.2, 99.8, 13, family="roman", text="1"))) is None


def _n_i_prime():
    # lib:bdac87f1694c p50: \delta_{N_{i'}}, row 247.0 at 10 pt
    return [g("delta", 10, 247.0, 322.2), g("N", 7, 244.39, 327.0),
            g("i", 5, 242.86, 331.7),
            g("prime", 5, 244.30, 333.5, family="math-symbol", text="′")]


def test_a_script_of_the_script_before_it_is_placed_one_level_down():
    assert structure.to_tex(_n_i_prime()) == r"\delta_{N_{i^{\prime}}}"


def test_a_raised_prime_is_a_superscript_at_the_smallest_size():
    i, p = _n_i_prime()[2:]
    assert structure.to_tex([i, p]) == r"i^{\prime}"


def test_a_full_size_raised_letter_is_still_refused():
    i = g("i", 5, 242.86, 331.7)
    assert structure.to_tex([i, g("j", 5, 244.30, 333.5)]) is None
