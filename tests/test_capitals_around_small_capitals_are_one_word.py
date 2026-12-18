r"""A word of full capitals and faked small capitals is one `\textsc{..}`, its case carrying the size.

Faked small capitals are capitals at 0.8 of the size, on the baseline, in the same face. A word mixing them with full
capitals before or after them (`ICLCite`, `CausalCoT`) read as plain capitals, `ICLCITE`: in `\textsc` an upper-case
letter sets full and a lower-case one small, so it is written `\textsc{ICLCite}`."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")


def _word(spec, font="ABCDEF+NimbusRomNo9L-Regu"):
    gs, x = [], 0.0
    for ch in spec:
        size = 10.91 if ch.isupper() else 8.73
        t = ch.upper()
        gs.append(dm.GlyphNode(id=f"g{x}", page=1, rect=(x, 453.15, x + 0.7 * size, 453.15 + size), text=t, cid=-1,
                               glyphname=t, fontname=font, family="text", size=size,
                               tex=texmap.TexToken(None, "unknown", None, "none"), matrix=(size, 0, 0, size, x, 453.15)))
        x += 0.7 * size
    return gs


@pytest.mark.parametrize("spec", ["ICLCite", "CausalCoT", "Greedy"])
def test_one_word(spec):
    assert dm._small_caps_word(_word(spec)) == r"\textsc{%s}" % spec


def test_full_capitals_alone_are_no_small_capitals():
    assert dm._small_caps_word(_word("ICL")) is None
