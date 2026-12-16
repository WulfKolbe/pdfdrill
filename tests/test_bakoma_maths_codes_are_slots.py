r"""BaKoMa's TrueType CM moves TeX's slots 0-32 to 0xA1-0xC3, and a PDF that sets it under WinAnsi names those
codes `exclamdown`, `cent`, `copyright`: two documents of the board's development pages printed `¡ ¢ ©` where
the page has a minus, a `\Delta`, a `\Phi`. In a maths face the code is the slot; a text face keeps its Latin-1
name, which may be a real pound sign."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

texmap = pytest.importorskip("pdfreader.texmap")


@pytest.mark.parametrize("font, code, name", [
    ("ABCDEF+CMSY10", 0xA1, "minus"),
    ("ABCDEF+CMSY10", 0xA2, "periodcentered"),
    ("ABCDEF+tbmi10-Bold", 0xA2, "Delta"),
    ("ABCDEF+Tbmi10Bold", 0xA9, "Phi"),
    ("ABCDEF+TRMI10W", 0xC1, "phi"),
    ("ABCDEF+tbmi10-Bold", 0xB2, "epsilon1"),
])
def test_a_maths_face_reads_the_slot(font, code, name):
    assert texmap.bakoma_maths_shift(font, code)
    assert texmap.cm_glyphname(font, code) == name


@pytest.mark.parametrize("font, code", [
    ("ABCDEF+CMR10", 0xA3),        # a text face: `sterling` there may be a real £
    ("ABCDEF+CMSY10", 0x41),       # below the shifted range
    ("ABCDEF+CMSY10", 0xAB),       # 0xAB, 0xAC are skipped by the shift
    ("ABCDEF+Times-Roman", 0xA9),  # no CM face at all
])
def test_elsewhere_the_name_stands(font, code):
    assert not texmap.bakoma_maths_shift(font, code)


@pytest.mark.parametrize("font, code, name", [
    ("ABCDEF+CMMI10", 0xB5, "mu"),               # a Type 1 CMMI10 under a WinAnsi /Differences: \mu, not \theta
    ("ABCDEF+CMSY10", 0xB7, "periodcentered"),   # ... and its CMSY10's \cdot, not \leq
])
def test_winansi_maths_names_stand(font, code, name):
    assert not texmap.bakoma_maths_shift(font, code, name)
    assert texmap.bakoma_maths_shift(font, code, "cent")


def test_the_slot_has_its_character():
    assert texmap.tex_name_char("minus") == "−"
    assert (texmap.tex_name_char("Phi") or texmap.agl_char("Phi")) == "Φ"
