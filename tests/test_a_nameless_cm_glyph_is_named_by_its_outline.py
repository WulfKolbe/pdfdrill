r"""A nameless glyph of a TrueType CM font is named by its outline (`pdfreader.outline_names`).

Word embeds CMSY10 as a Type0 font over a nameless TrueType program: the code is the subset's glyph id, and
lib:7ab38efe8335 p4/p7 read 232 minus signs as `(cid:131)`. Here each reference glyph is redrawn as such a program
would hold it -- 2048 units to the em, its origin moved -- and must be found again; look-alikes that differ only in
size (`\cdot`, `\bullet`) or in place (CMEX's left and right bracket extensions) must not be confused."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

pytest.importorskip("fontTools")
pytest.importorskip("numpy")
on = pytest.importorskip("pdfreader.outline_names")


def _ref(family):
    ref = on._reference(family)
    if not ref:
        pytest.skip(f"{family}.pfb not found (kpsewhich / TeX fonts)")
    return ref


def _as_truetype(ref, name):
    """The reference glyph's signature, as a 2048-unit program with its outline shifted would give it."""
    contours, _box, _wh = ref[name]
    k = 2048 / 1000.0
    moved = [[(x * k + 0.0, y * k - 37.0) for x, y in c] for c in contours]
    return on._signature(moved, 2048.0)


@pytest.mark.parametrize("name", ["minus", "lessequal", "greaterequal", "arrowdblright", "multiply",
                                  "periodcentered", "bullet", "plusminus", "universal"])
def test_a_cmsy_outline_finds_its_name(name):
    ref = _ref("cmsy10")
    assert on.best_name(_as_truetype(ref, name), ref) == name


@pytest.mark.parametrize("name", ["bracketleftex", "bracketrightex", "bracketlefttp", "braceex", "summationdisplay"])
def test_a_cmex_piece_finds_its_name(name):
    ref = _ref("cmex10")
    assert on.best_name(_as_truetype(ref, name), ref) == name


def test_a_shape_the_font_does_not_have_stays_nameless():
    ref = _ref("cmsy10")
    tri = [[(0, 0), (1000, 0), (500, 120)]]          # a flat sliver: no CMSY glyph
    assert on.best_name(on._signature(tri, 1000.0), ref) is None


def test_only_cm_fonts_are_asked():
    assert on.is_cm("HJNCGG+CMSY10") and on.is_cm("CMEX10") and on.is_cm("ABCDEF+CMMI7")
    assert not on.is_cm("HJNCGG+Symbol") and not on.is_cm("ABCDEF+Times-Roman") and not on.is_cm("CMSSI")


def test_an_unreadable_path_names_nothing():
    assert on.glyph_name("/nonexistent/x.pdf", "ABCDEF+CMSY10", 131) is None
