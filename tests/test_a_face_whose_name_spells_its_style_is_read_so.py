r"""A face whose name spells its style is read in that style.

The style census of the judged pages found 2,611 glyphs set italic or bold on
the ink and plain in our reading, because `is_italic` / `is_bold` could not
read four names:

    AdvCaeciliaIt      italic   630   a CamelCase `It` closing the name
    MinionPro-CnIt     italic    42   condensed italic: `Cn` before `It`
    LinBiolinumTB      bold     154   Biolinum names its faces as Libertine does
    txbtt              bold    1785   txfonts' bold typewriter

and a bold whose width or slant follows its weight, `HelveticaNeueLTStd-BdCn`
(a board page's running head).

The Advent TeX fonts carry the face after a dot on a hashed name
(`AdvTT<hash>.I`, `.B`, `.BI`); the bare `AdvTT<hash>` is the roman.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

from pdfreader import texmap


@pytest.mark.parametrize("name", ["AdvCaeciliaIt", "ABCDEF+AdvCaeciliaIt",
                                  "AdvCaeciliaBdIt", "MinionPro-CnIt",
                                  "LinBiolinumTI", "MPIILE+AdvTT74b11a14.I",
                                  "AdvTT212dd343.BI"])
def test_italic(name):
    assert texmap.is_italic(name)


@pytest.mark.parametrize("name", ["LinBiolinumTB", "txbtt", "ABCDEF+txbtt",
                                  "HelveticaNeueLTStd-BdCn", "HelveticaNeueLTStd-BdCnO",
                                  "MPIIJA+AdvTT7ba55b3c.B", "AdvTT212dd343.BI"])
def test_bold(name):
    assert texmap.is_bold(name)


@pytest.mark.parametrize("name", ["AdvCaecilia", "MinionPro-Cn", "LinBiolinumT",
                                  "txtt", "txr", "Exhibit", "Summit", "HelveticaNeueLTStd-MdCn",
                                  "MPIIJD+AdvTTc5020120", "AdvTTc5020120+22"])
def test_plain(name):
    assert not texmap.is_italic(name)
    assert not texmap.is_bold(name)


def test_the_typewriter_stays_typewriter_when_bold():
    assert texmap.emphasis_for(["txbtt"])[:1] == [r"\texttt"]
    assert r"\textbf" in texmap.emphasis_for(["txbtt"])
