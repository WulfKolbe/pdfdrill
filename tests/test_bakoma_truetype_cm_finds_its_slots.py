r"""BaKoMa's TrueType Computer Modern: math italic named TRMI10W / Tbmi10Bold, declared WinAnsi with no names, and
TeX's slots 0-32 moved to 0xA1-0xAA and 0xAD-0xC3. The family and the shifted slot give the glyph."""
import json

import pytest

from pdfreader import texmap as T
from pdfreader import texmap_dump as D


@pytest.mark.parametrize("font", ["TRMI10W", "ABCDEF+Tbmi10Bold", "tbmi10-Bold"])
def test_the_truetype_names_are_math_italic(font):
    assert T.family_of(font) == "math-italic"


@pytest.mark.parametrize("font, code, name", [
    ("TRMI10W", 0xA2, "Delta"), ("TRMI10W", 0xA9, "Phi"), ("TRMI10W", 0xAD, "Omega"), ("TRMI10W", 0xC3, "psi"),
    ("tbmi10-Bold", 97, "a"), ("CMSY10", 0xA1, "minus"), ("CMSY10", 0xC3, "arrowleft")])
def test_a_shifted_code_is_its_tex_slot(font, code, name):
    assert T.cm_glyphname(font, code) == name


def test_oml_and_oms_slots_0_to_32_are_filled():
    assert all(k in T.CM_ENCODING["CMMI"] for k in range(34))
    assert all(k in T.CM_ENCODING["CMSY"] for k in range(33))


def test_the_shift_is_in_the_data_file():
    doc = json.loads(D.DATA.read_text(encoding="utf-8"))
    assert doc["bakoma_shift"]["162"] == 1 and doc["bakoma_shift"]["195"] == 32 and len(doc["bakoma_shift"]) == 33
