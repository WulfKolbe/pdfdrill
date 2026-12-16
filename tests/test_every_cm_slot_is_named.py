r"""Every slot below 128 of the CM fonts has its name, from the fonts' own built-in encodings, so a CM font that
states no glyph names still reads: CMTI's `ff` at 11 read U+FFFD ("Tu�y"), which the drill counts as unread."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

T = pytest.importorskip("pdfreader.texmap")


@pytest.mark.parametrize("font, cid, name", [
    ("LUGXIG+CMTI9", 11, "ff"), ("LUGXIG+CMTI9", 36, "sterling"), ("ABCDEF+CMBX10", 4, "Xi"),
    ("ABCDEF+CMTT10", 95, "underscore"), ("ABCDEF+CMR10", 95, "dotaccent"), ("ABCDEF+CMEX10", 0, "parenleftbig"),
    ("ABCDEF+CMMI10", 127, "tie"), ("ABCDEF+CMSY10", 0, "minus")])
def test_slot(font, cid, name):
    assert T.cm_glyphname(font, cid) == name


@pytest.mark.parametrize("w", ["CMR", "CMMI", "CMSY", "CMEX", "CMBX", "CMTI", "CMTT"])
def test_every_slot_below_128_is_named(w):
    assert all(c in T.CM_ENCODING[w] for c in range(128)), sorted(set(range(128)) - set(T.CM_ENCODING[w]))
