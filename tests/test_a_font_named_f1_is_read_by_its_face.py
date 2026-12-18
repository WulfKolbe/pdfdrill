r"""A font whose name says nothing is read by the face the reader gives it.

`F1`, `CIDFont+F3` and a nameless Type 3 font name no face, so the face rule read regular upright where the page set
Arial Bold or cmbx10. pdf2mmd3's records carry `font_face` for such a font; where present it names the glyph's font."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

pytest.importorskip("pdfdrill_pdfminer")
src = pytest.importorskip("pdfreader.pdfread_source")


def _rec(**kw):
    # a glyph record of pdf2mmd3 `records`, as the face build writes it for a nameless Type 3 font
    r = {"t": "glyph", "n": 0, "font": "unknown", "font_obj": [56, 0], "cid": 72, "text": "H", "glyphname": "H",
         "size": 10, "tf": 10, "matrix": [1, 0, 0, 1, 50, 700], "scaling": 1, "rise": 0, "adv": 8.99,
         "bbox": [50, 697.5, 58.99, 707.5], "upright": True, "render_mode": 0, "invisible": False,
         "render_mode_pdf": 0, "fill_raw": 0, "ink": None}
    r.update(kw)
    return r


def test_the_face_names_the_font():
    assert src._char(_rec(font_face="cmbx10")).fontname == "cmbx10"


def test_without_a_face_the_font_keeps_its_own_name():
    assert src._char(_rec()).fontname == "unknown"


def test_a_dvips_code_name_gives_way_to_the_code_under_a_face():
    # a nameless bitmap Type 3 font drawn as msbm10: dvips names its glyph `a78`, the code is 78
    c = src._char(_rec(font_face="msbm10", cid=78, text="N", glyphname="a78"))
    assert c.fontname == "msbm10" and c.glyphname is None


def test_a_name_without_a_face_is_kept():
    assert src._char(_rec(cid=78, text="N", glyphname="a78")).glyphname == "a78"
