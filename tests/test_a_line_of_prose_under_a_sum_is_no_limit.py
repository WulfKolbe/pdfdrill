r"""A line of prose under an inline `\sum` is not its lower limit.

A page set in Latin Modern Math at 13.1 pt beside 10.9 pt prose put the next line of prose 29.9 pt under a `\sum`,
inside the limit window and, by chance, centred on the operator; it was gathered as the lower limit, and the two
lines became one maths span from the first formula to the end. A limit that opens with a word is set in script size."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")


def _g(text, x, size, base, font="ABCDEF+DejaVuSerif", family="text"):
    return dm.GlyphNode(id=f"g{x}", page=1, rect=(x, base - 0.2 * size, x + 0.55 * size, base + 0.7 * size), text=text,
                        cid=-1, glyphname=None, fontname=font, family=family, size=size,
                        tex=texmap.TexToken(text, "atom", None, "corpus"), matrix=(size, 0, 0, size, x, base))


def _word(w, x, size, base):
    return [_g(c, x + k * 0.55 * size, size, base) for k, c in enumerate(w)]


_SUM = _g("∑", 110.8, 13.1, 506.1, font="ABCDEF+LatinModernMath-Regular", family="unicode-math")


def test_a_line_of_prose_is_not_a_limit():
    assert dm._a_prose_line(_word("Betrachtung", 54.0, 10.9, 476.2), _SUM)


def test_a_limit_opening_with_a_word_in_script_size_is_a_limit():
    assert not dm._a_prose_line(_word("causal", 100.0, 7.0, 490.0), _g("∑", 105.0, 10.0, 500.0))


def test_a_limit_of_symbols_is_a_limit():
    row = [_g("k", 124.7, 9.2, 500.2, family="unicode-math"), _g("=", 130.2, 9.2, 500.2, family="unicode-math"),
           _g("1", 137.4, 9.2, 500.2, family="unicode-math")]
    assert not dm._a_prose_line(row, _SUM)
