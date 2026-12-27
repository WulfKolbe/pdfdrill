"""Edge cases of the line-end hyphen decision, by the kinds of the code
doctrine (2026-12-26): empty input on either side, a hyphen with no word
before it, punctuation around the pieces, letters outside ASCII, the two
pieces of evidence against each other, and a mark after the right piece.
All content here is invented.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from docmodel.text_utils import hyphen_compounds, real_hyphen   # noqa: E402


def test_nothing_on_either_side_is_no_real_hyphen():
    assert not real_hyphen("", "")
    assert not real_hyphen("a pre-", "")
    assert not real_hyphen("", "fix it")
    assert not real_hyphen("   ", "fix")


def test_a_hyphen_with_no_word_before_it_is_none():
    assert not real_hyphen("-", "word")
    assert not real_hyphen("a -", "word")
    assert not real_hyphen("-", "x2b y")         # no left piece, though the right holds a digit


def test_punctuation_around_the_pieces_does_not_count():
    assert not real_hyphen("(pre-", "fix)")
    assert real_hyphen("(pre-", "fix)", frozenset({"pre-fix"}))
    assert not real_hyphen("the pre-", "fix.")


def test_letters_outside_ascii_are_letters():
    assert not real_hyphen("die Über-", "setzung")
    assert real_hyphen("die Über-", "setzung", hyphen_compounds(["eine Über-setzung hier"]))
    # a document word with a letter outside ASCII overrules the digit rule too
    assert not real_hyphen("die Ü2-", "ber x", hyphen_compounds(["ein Ü2ber hier"]))


def test_the_document_word_beats_the_tex_rule_and_the_pair_beats_the_word():
    w = frozenset({"pqr2st"})
    assert real_hyphen("the pqr2-", "st value")
    assert not real_hyphen("the pqr2-", "st value", w)
    assert real_hyphen("the pqr2-", "st value", w | {"pqr2-st"})


def test_a_mark_after_the_right_piece_is_not_a_digit_of_the_word():
    assert not real_hyphen("the evalua-", "tion12 shows")
    assert not real_hyphen("the evalua-", "tion[4] shows")
    assert real_hyphen("the evalua-", "tion2b shows")          # a digit inside the word


def test_compounds_hold_pairs_inside_a_line_and_words():
    c = hyphen_compounds(["a well-known x-ray result", "", None])
    assert {"well-known", "x-ray", "well", "result"} <= c
    assert "result-" not in c and not any(k.endswith("-") for k in c)
