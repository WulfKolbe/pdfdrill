"""Word-made Computer Modern: `TeX_CM_Maths_Symbols` / `TeX_CM_Maths_Extension` (held-out lib:a5bfafbb1e44 p8).

The fonts keep CM's layout below code 128 and name no glyph; code 0 is outside their width tables, and the
Extension font's code 129 is a piece of a root's bar. Read as text they wrote U+FFFD for every minus,
`\\sqrt̅2̅b̅a̅..` for `\\sqrt{b^{2} - 4ac}`, and left the big delimiters in the row above."""
from pdfreader import texmap as T
from pdfreader import docmodel_six as dm

S, E = "TYOBPK+TeX_CM_Maths_Symbols", "GAPNZN+TeX_CM_Maths_Extension"


def test_the_fonts_are_cm_maths_fonts():
    assert T.family_of(S) == "math-symbol" and T.family_of(E) == "math-extension"
    assert T.family_of("NLRUJS+TeX_CM_Roman") == "text"


def test_their_codes_under_128_have_cm_names_and_their_own_codes_keep_their_tounicode():
    assert [T.cm_glyphname(S, c) for c in (0, 6, 112)] == ["minus", "plusminus", "radical"]
    assert [T.cm_glyphname(E, c) for c in (0, 1, 2, 3, 90)] == [
        "parenleftbig", "parenrightbig", "bracketleftbig", "bracketrightbig", "integraldisplay"]
    assert T.cm_glyphname(S, 133) is None and T.cm_glyphname(E, 129) is None


def test_code_0_advances_as_in_cm_and_no_other_code_is_touched():
    assert T.word_cm_width(S, 0) == 0.778 and T.word_cm_width(E, 0) == 0.458
    assert T.word_cm_width(S, 1) is None and T.word_cm_width("TYOBPK+CMSY10", 0) is None


def test_a_bar_piece_is_only_the_extension_fonts_129():
    assert T.word_cm_bar(E, 129)
    assert not T.word_cm_bar(S, 129) and not T.word_cm_bar(E, 128) and not T.word_cm_bar("ABCDEF+CMEX10", 129)


def test_abutting_pieces_on_one_height_are_one_bar():
    pieces = [(80.3, 737.69, 81.9, 738.01), (78.6, 737.69, 80.3, 738.01), (81.9, 737.69, 83.6, 738.01),
              (200.0, 737.69, 201.6, 738.01),            # another root on the same row
              (78.6, 600.0, 80.3, 600.3)]                # another row
    assert dm._joined_bars(pieces) == [(78.6, 600.0, 80.3, 600.3), (78.6, 737.69, 83.6, 738.01),
                                       (200.0, 737.69, 201.6, 738.01)]
