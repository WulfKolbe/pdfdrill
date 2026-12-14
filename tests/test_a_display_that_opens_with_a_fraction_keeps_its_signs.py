r"""The text line above a display takes nothing out of it, and a number stands once.

Board state 171: 1805.01788 p3's `relevance, i.e.:` took the first sum of the display under it, which opens with a
fraction; lib:58b03e9a7cdb p263 set `(A.2.4)` twice; 0864 p4 read a bracket of the sentence as maths.
"""
from types import SimpleNamespace

from pdfreader import docmodel_six as dm


def _g(stream, x, base, size=9.0):
    return SimpleNamespace(stream=stream, rect=(x, base - 2, x + 5, base + 7), baseline=base, size=size)


BAR = SimpleNamespace(role="fraction", rect=(100.0, 474.8, 130.0, 474.8))


def _opens(above_baseline):
    colon, total, upper, first = (_g(1, 90, above_baseline), _g(2, 100, 486.7), _g(3, 106, 483.9, 7), _g(4, 106, 476.7, 7))
    # rows: 0 the line before, 1 the band the sum stands in, 2 the limit's row
    idx, at = [(1, 0), (2, 1), (3, 1), (4, 2)], {g.stream: g for g in (colon, total, upper, first)}
    return [dm._opens_its_display(g, colon, 1, idx, at, [BAR], 9.0) for g in (total, upper)]


def test_a_numerator_that_opens_its_display_goes_with_the_glyph_after_it():
    """the sum; its upper limit follows it as any script does (`_followed_row`)"""
    assert _opens(494.8) == [2, None]


def test_a_numerator_behind_its_own_row_is_led_by_the_glyph_before_it():
    """`= \\frac{..}`: the `=` stands on the bar's line"""
    assert _opens(472.5) == [None, None]


def test_the_number_is_taken_out_of_the_display_whatever_its_face():
    tex = "\\[\nx < 1 ,\\hspace{4.28em}(\\mathrm{A}.2.4)\n\\]"
    assert dm._without_its_number(tex, "(A.2.4)") == "\\[\nx < 1 ,\n\\]"


def test_another_number_at_the_end_stays():
    tex = "\\[\nf(2.4)\n\\]"
    assert dm._without_its_number(tex, "(A.2.4)") == tex
