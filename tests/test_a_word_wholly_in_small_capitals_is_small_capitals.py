r"""A word set wholly in reduced capitals is `\textsc`, and Linux Biolinum is a sans face.

A bibliography set its label words as capitals of the text face at 0.8 of its size, with no full capital to open
them; measured against a first capital that is not there, eleven small capitals read as eleven full capitals. And a
glossary that opens each line with a term in LinBiolinumO read no `\textsf` anywhere."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")

_FONT = "ABCDEF+NimbusRomNo9L-Regu"


def _g(text, x, size, base=253.26):
    return dm.GlyphNode(id=f"g{x}", page=1, rect=(x, base - 0.2 * size, x + 0.6 * size, base + 0.7 * size), text=text,
                        cid=-1, glyphname=text, fontname=_FONT, family="text", size=size,
                        tex=texmap.TexToken(text, "atom", None, "corpus"), matrix=(size, 0, 0, size, x, base))


def _word(w, size, tail=""):
    gs = [_g(c, 343.7 + 4.5 * k, size) for k, c in enumerate(w)]
    return gs + [_g(c, 343.7 + 4.5 * (len(w) + k), 7.97) for k, c in enumerate(tail)]


def test_a_word_of_small_capitals_alone_in_its_span_is_textsc():
    live = _word("DALIBERATOR", 6.38, ":")
    assert dm._all_small_caps_word(live, live, 7.97) == r"\textsc{daliberator}:"


def test_capitals_at_the_text_size_stay_capitals():
    live = _word("NASA", 7.97)
    assert dm._all_small_caps_word(live, live, 7.97) is None


def test_a_word_with_a_lowercase_letter_is_no_small_capitals():
    live = _word("DAlib", 6.38)
    assert dm._all_small_caps_word(live, live, 7.97) is None


@pytest.mark.parametrize("font", ["ABCDEF+LinBiolinumO", "ABCDEF+LinBiolinumOB", "ABCDEF+LinBiolinumT"])
def test_linux_biolinum_is_a_sans_face(font):
    assert texmap.is_sans_serif(font)


def test_linux_libertine_is_no_sans_face():
    assert not texmap.is_sans_serif("ABCDEF+LinLibertineO")
