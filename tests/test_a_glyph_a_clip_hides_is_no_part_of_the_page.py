"""A glyph the clipping region in force hides completely is not on the page.

A figure embedded as a form can carry a whole page of text its /BBox cuts
away; a renderer shows none of it, and the reading must not read it either.
pdfread hands every glyph on with the clip box in force; the build drops the
ones wholly outside it, and keeps a glyph the clip only cuts through."""
import pytest

src = pytest.importorskip("pdfreader.pdfread_source")
pytest.importorskip("pdfdrill_pdfminer")


def _glyph(n, x, clip):
    r = {"t": "glyph", "n": n, "text": "a", "matrix": [10, 0, 0, 10, x, 200],
         "font": "NimbusRomNo9L-Regu", "cid": 97, "glyphname": "a",
         "render_mode_pdf": 0, "tf": 10, "scaling": 100, "rise": 0,
         "adv": 4.4, "upright": True, "bbox": [x, 197.8, x + 4.4, 207.8],
         "size": 10.0}
    if clip is not None:
        r[src.CLIP_FIELD] = clip
    return r


def _read(monkeypatch, glyphs):
    recs = [{"t": "page", "page": 1, "mediabox": [0, 0, 612, 792]}]
    recs += glyphs + [{"t": "end"}]
    monkeypatch.setattr(src, "_records", lambda path, pages: iter(recs))
    page, _seen = src.read("x.pdf", None, ink=False)["pairs"][0]
    return [c.record_n for c in page]


def test_a_glyph_outside_the_clip_is_dropped(monkeypatch):
    box = [90, 100, 300, 400]
    assert _read(monkeypatch, [_glyph(1, 100, box), _glyph(2, 50, box)]) == [1]


def test_a_glyph_the_clip_cuts_through_stays(monkeypatch):
    assert _read(monkeypatch, [_glyph(1, 88, [90, 100, 300, 400])]) == [1]


def test_without_the_field_nothing_is_dropped(monkeypatch):
    assert _read(monkeypatch, [_glyph(1, 100, None), _glyph(2, -50, None)]) == [1, 2]
