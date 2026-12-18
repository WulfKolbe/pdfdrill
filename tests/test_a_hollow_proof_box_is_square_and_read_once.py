r"""The box that ends a proof is written with its own fill, and once.

AMS's `square` (MSAM10 code 3) is hollow: written `\blacksquare` for every box, it was the wrong character. And when
the box gets a `qed_symbol` line of its own, its host line loses it: kept, the one glyph was read twice."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


class _G:
    def __init__(self, name, text):
        self.glyphname, self.text = name, text


@pytest.mark.parametrize("name, text, hollow", [("square", "□", True), ("uni25A1", "□", True),
                                                ("squaresolid", "■", False), (None, "■", False)])
def test_the_fill_is_the_glyph_s(name, text, hollow):
    assert dm._hollow_box(_G(name, text)) is hollow


@pytest.mark.parametrize("text, want", [
    (r"and linearity. $\blacksquare$", "and linearity."),
    (r"hence, $f = 1\hspace{3.1em}\square$", "hence, $f = 1$"),
    (r"\[ a = b \qquad \square \]", r"\[ a = b \]"),
    (r"a square $\square x$ inside", r"a square $\square x$ inside"),
])
def test_the_host_loses_the_box(text, want):
    assert dm._without_trailing_box(text) == want
