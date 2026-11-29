"""On the pdfread route a glyph's id is its record's drawing-order counter `n`
(contracts/region.md), and pdfminer's LTPage.analyze is not run: the build
read nothing of its grouping but the order that numbered the glyphs."""
import pytest

src = pytest.importorskip("pdfreader.pdfread_source")


def test_the_record_counter_travels_with_the_glyph():
    r = {"t": "glyph", "n": 42, "text": "x", "matrix": [10, 0, 0, 10, 100, 200],
         "font": "CMMI10", "cid": 120, "glyphname": "x", "render_mode_pdf": 0,
         "tf": 10, "scaling": 100, "rise": 0, "adv": 5.7, "upright": True,
         "bbox": [100, 197.8, 105.7, 207.8], "size": 10.0}
    c = src._char(r)
    assert c.record_n == 42


def test_analyze_is_not_called():
    import inspect
    assert "page.analyze(" not in inspect.getsource(src.read)
