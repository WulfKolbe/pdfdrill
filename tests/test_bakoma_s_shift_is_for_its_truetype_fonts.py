"""BaKoMa's TrueType CM moves TeX's slots 0-32 to 0xA1-0xC3; a real Type 1 CM font does not.

glyphdrill3 applied the shift to an embedded Type 1 CMSY10 and read its code 183 (`periodcentered`) as `\\leq`
(BaKoMa 0xB7 = slot 20) on every page that had it. pdfdrill's reader kept a NAMED 183, but a NAMELESS code from 128
in a CMSY/CMMI/CMEX face was shifted whatever the font was: the guard below, for that known class (drawn, no page)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import outline_names, texmap

_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "psred" / "math" / "f15.pdf"


def test_a_nameless_high_code_of_a_type1_cm_font_is_not_a_moved_slot():
    assert texmap.cm_glyphname("ABCDEF+CMSY10", 0xB7) == "lessequal"              # BaKoMa's TrueType: slot 20
    assert texmap.cm_glyphname("ABCDEF+CMSY10", 0xB7, shifted=False) is None      # Type 1: no answer, not `\leq`
    assert texmap.cm_glyphname("ABCDEF+CMSY10", 1, shifted=False) == "periodcentered"   # below 128 unchanged


def test_the_reader_knows_an_embedded_type1_font():
    assert outline_names.is_type1(str(_FIXTURE), "BUDOJC+CMSY10")      # pdflatex's CMSY10, Type 1, Builtin
    assert not outline_names.is_type1(str(_FIXTURE), "NOSUCH+CMSY10")
    assert not outline_names.is_type1("", "BUDOJC+CMSY10")
