"""On a Times page, a number in Computer Modern is the author's `$15$`.

Read as text it is set in the page's Times digits; read as maths, in CM's, as
the page has it. A number that touches a letter of the text face stays prose
("32x32"): the letter would follow it into maths and change face.
"""
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import docmodel_six as dm


def _g(text, x, cm=False):
    return NS(text=text, rect=(x, 0.0, x + 5.0, 10.0), size=10.0,
              family="text-cm" if cm else "text",
              fontname="CMR10" if cm else "NimbusRomNo9L-Regu")


def _word(s, x, cm=False):
    return [_g(c, x + 5.0 * i, cm) for i, c in enumerate(s)]


def test_a_cm_number_between_words_is_maths():
    gs = _word("particular,", 0) + _word("15", 60, cm=True) + _word("cases", 75)
    marks = dm._cm_maths_marks(gs)
    assert {g.text for g in gs if id(g) in marks} == {"1", "5"}


def test_a_cm_number_touching_a_letter_stays_prose():
    gs = (_word("images", 0) + _word("32", 40, cm=True) + _word("x", 50)
          + _word("32", 55, cm=True) + _word("dimensional", 70))
    assert not dm._cm_maths_marks(gs)


def test_a_times_number_is_not_touched():
    gs = _word("particular,", 0) + _word("15", 60) + _word("cases", 75)
    assert not dm._cm_maths_marks(gs)


def test_a_cm_number_touching_a_hyphen_stays_prose():
    gs = _word("a", 0) + _word("2", 10, cm=True) + _word("-form", 15)
    assert not dm._cm_maths_marks(gs)


def test_a_cm_number_far_from_any_word_is_not_a_sentences():
    gs = _word("with", 0) + _word("5", 100, cm=True)
    assert not dm._cm_maths_marks(gs)
