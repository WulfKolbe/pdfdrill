"""pdfdrill.latexin.placement: the share of a reference's prose words a reading puts on their printed line.
Invented text only."""
from pdfdrill.latexin import placement as P


def _ln(i, text, merged=None):
    d = {"id": i, "type": "text", "text": text}
    if merged:
        d["merged_ids"] = merged
    return d


GEOMETRIC = {"pages": [{"lines": [
    _ln("a", "Every bounded sequence of real"),
    _ln("b", "numbers has a convergent subsequence"),
    _ln("c", "\\(x_n\\) whose limit lies in the closure.")]}]}
REF = ["Every bounded sequence of real numbers has a convergent subsequence $x_n$ whose limit lies in the "
       "closure."]


def test_the_geometric_reading_places_every_word_right():
    assert P.placement(REF, GEOMETRIC, GEOMETRIC) == [{"word": (13, 13), "formula": (0, 0), "unplaced": (0, 0)}]


def test_a_word_moved_to_the_line_above_is_counted_wrong():
    moved = {"pages": [{"lines": [
        _ln("a", "Every bounded sequence of real numbers"),
        _ln("b", "has a convergent subsequence"),
        _ln("c", "\\(x_n\\) whose limit lies in the closure.")]}]}
    assert P.placement(REF, GEOMETRIC, moved) == [{"word": (12, 13), "formula": (0, 0), "unplaced": (0, 0)}]


def test_a_merged_line_stands_for_the_lines_it_merged():
    merged = {"pages": [{"lines": [
        _ln("a", "Every bounded sequence of real numbers has a convergent subsequence", merged=["b"]),
        _ln("c", "\\(x_n\\) whose limit lies in the closure.")]}]}
    assert P.placement(REF, GEOMETRIC, merged) == [{"word": (13, 13), "formula": (0, 0), "unplaced": (0, 0)}]


def test_maths_and_markup_are_not_prose():
    assert P.prose("the \\emph{limit} $x_n$ of \\(y\\) \\cite{k} holds") == "the limit of holds"


def test_a_word_met_only_by_chance_on_a_garbled_line_is_not_counted():
    """the geometric reading garbled its second line; "numbers" shares a few letters with it by chance and has
    no true line, so where the measured reading puts it counts neither way"""
    garbled = {"pages": [{"lines": [
        _ln("a", "Every bounded sequence of real"),
        _ln("b", "nwmqz hxs a cqnvzrgznt svbsequence"),
        _ln("c", "\\(x_n\\) whose limit lies in the closure.")]}]}
    right, counted = P.placement(REF, garbled, garbled)[0]["word"]
    assert right == counted and counted < 13


def test_an_inline_formula_one_line_down_is_counted_wrong():
    """an inline formula is placed by its letters and digits; set at the start of the next line instead of the
    end of its own, it counts wrong"""
    ref = ["Let us be given $a_{12}+b$ and take the bound $M_{2k}$ for every index."]
    geo = {"pages": [{"lines": [_ln("a", "Let us be given \\(a_{12}+b\\)"),
                                _ln("b", "and take the bound \\(M_{2k}\\) for every index.")]}]}
    down = {"pages": [{"lines": [_ln("a", "Let us be given"),
                                 _ln("b", "\\(a_{12}+b\\) and take the bound \\(M_{2k}\\) for every index.")]}]}
    assert P.placement(ref, geo, geo)[0]["formula"] == (2, 2)
    assert P.placement(ref, geo, down)[0]["formula"] == (1, 2)


def test_a_token_the_reading_lost_counts_wrong():
    lost = {"pages": [{"lines": [_ln("a", "Every bounded sequence of"),
                                 _ln("b", "numbers has a convergent subsequence"),
                                 _ln("c", "\\(x_n\\) whose limit lies in the closure.")]}]}
    row = P.placement(REF, GEOMETRIC, lost)[0]
    assert row["word"] == (12, 13) and row["unplaced"] == (1, 0)


def test_a_formula_is_read_by_letters_and_digits_without_command_names():
    assert P.tokens("so \\(\\frac{a_1}{b}\\) and \\[x\\]") == [("word", "so"), ("formula", "a1b"), ("word", "and")]
