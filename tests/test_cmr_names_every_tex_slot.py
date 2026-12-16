r"""CMR's TeX slots are named wherever the font states no names: BaKoMa's and matplotlib's cmr10 set `\Xi`,
`\Upsilon`, `\Psi` at 4, 7, 9, which the corpus had not named. And texmap.json gives a text family's capital Greek,
which pdfdrill reads through `greek_latex`, so that a reader of the file finds them too."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

T = pytest.importorskip("pdfreader.texmap")
D = pytest.importorskip("pdfreader.texmap_dump")


@pytest.mark.parametrize("cid, name", [(4, "Xi"), (7, "Upsilon"), (9, "Psi"), (16, "dotlessi"), (25, "germandbls"),
                                       (124, "emdash"), (0, "Gamma"), (48, "zero")])
def test_cmr_slot(cid, name):
    assert T.cm_glyphname("ABCDEF+CMR10", cid) == name


def test_bakoma_cmr_shifted_slot_is_named():
    assert T.cm_glyphname("CMR10", 0xA1 + 9) == "Psi"


def test_a_text_family_gives_its_capital_greek_in_the_data():
    data = json.loads(D.DATA.read_text())
    assert data["glyph_names"]["text-cm"]["Xi"][0] == r"\Xi"
    assert data["glyph_names"]["text-cm"]["Psi"][0] == r"\Psi"
    assert data["cid_tables"]["cm"]["CMR"]["7"] == "Upsilon"


dm = pytest.importorskip("pdfreader.docmodel_six")


def _one(text, tex, name=None):
    return dm.GlyphNode(id="a", page=1, rect=(0.0, 0.0, 2.35, 8.0), text=text, cid=95, glyphname=name,
                        fontname="X+CMR8", family="text-cm", size=8.0, tex=tex, matrix=(8.0, 0, 0, 8.0, 0.0, 2.0))


def test_an_accent_with_nothing_under_it_keeps_its_ink_in_maths():
    g = _one("_", T.project("text-cm", "dotaccent"), "dotaccent")
    assert dm._run_text_raw([g], maths_mode=True) == r"\dot{}"


def test_a_tex_special_is_escaped_in_maths():
    assert dm._run_text_raw([_one("_", T.UNKNOWN)], maths_mode=True) == r"\_"
