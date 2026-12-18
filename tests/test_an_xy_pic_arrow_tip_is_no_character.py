r"""A drawing font's glyph without a character is a stroke: it writes nothing into the text.

Xy-pic draws arrow tips and tails as glyphs of `xyatip10`/`xybtip10` (`d15`, `d47`, ..) with no Unicode. A page's
diagrams wrote ten U+FFFD into its lines, and the drill called the page DEGRADED for "10 unread characters". The
diagram is cut from their boxes; the text has nothing of them. And two superscripts in a row on one base are one:
LaTeX refuses `D^{\prime}^{\prime}`."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")


def _g(text, font, name):
    return dm.GlyphNode(id="g", page=1, rect=(0, 0, 5, 5), text=text, cid=15, glyphname=name, fontname=font,
                        family="text", size=10.0, tex=texmap.TexToken(None, "unknown", None, "none"),
                        matrix=(10, 0, 0, 10, 0, 0))


def test_an_arrow_tip_writes_nothing():
    assert dm._glyph_text(_g("�", "ZKPDEM+XYCMAT-Medium", "d15")) == ""
    assert dm._glyph_text(_g("(cid:47)", "ABCDEF+xybtip10", "d47")) == ""


def test_a_letter_of_a_text_font_is_kept():
    assert dm._glyph_text(_g("D", "ABCDEF+CMR12", "D")) == "D"


@pytest.mark.parametrize("text, want", [(r"D^{\prime}^{\prime} F", r"D^{\prime\prime} F"),
                                        (r"x_{1}^{2}", r"x_{1}^{2}"), (r"a_{i}_{j}", r"a_{ij}")])
def test_one_script_each(text, want):
    assert dm._one_script_each(text) == want
