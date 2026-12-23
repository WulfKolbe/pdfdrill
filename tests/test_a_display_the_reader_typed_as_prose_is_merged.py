r"""A display the reader typed as prose takes the author's display, when the line lies on the display's own box
(most of its height, half the line's width); a prose line that only touches the box keeps its text (T-0214).

The author's source says where a display is; the reader's type does not. pdfreader writes a display it flattened as one
`text` line (`Fq=14∑i,j∣Qij∣2qˆλi+2λj˙, (2.4)`), and 79 of the 85 displays the glyph reader's reading had merged and
pdfreader's had not were such lines (218 outside pages)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfdrill.latexin import merge  # noqa: E402

TEX = "Some prose before the display.\n\\[\nF_q=\\frac14\\sum_{i,j}|Q_{ij}|^2\n\\]\nSome prose after it.\n"


def _line(kind, text, x0, y0, x1, y1, **kw):
    return {"type": kind, "text": text, "region": {"top_left_x": x0, "top_left_y": y0, "width": x1 - x0,
                                                     "height": y1 - y0}, **kw}


def _source_page():
    return {"page_height": 2750, "lines": [_line("text", "", 100, 400, 1500, 440, source_line=1),
                                           _line("text", "", 500, 500, 1100, 560, source_line=3),
                                           _line("text", "", 500, 500, 1100, 560, source_line=4),
                                           _line("text", "", 100, 600, 1500, 640, source_line=5)]}


def test_a_flattened_display_typed_as_prose_takes_the_authors_display():
    page = {"lines": [_line("text", "Some prose before the display.", 100, 400, 1500, 440),
                      _line("text", "Fq=14∑i,j∣Qij∣2", 510, 505, 1090, 555),
                      _line("text", "Some prose after it.", 100, 600, 1500, 640)]}
    assert merge.merge_page(page, _source_page(), TEX, {}) == 1
    d = page["lines"][1]
    assert d["drill"]["merged"] == "latexin display" and "\\frac14\\sum_{i,j}" in d["text"]
    assert d["text_pdf"] == "Fq=14∑i,j∣Qij∣2"
    assert [l["text"] for l in (page["lines"][0], page["lines"][2])] == ["Some prose before the display.",
                                                                         "Some prose after it."]


def test_a_prose_line_reaching_past_the_display_keeps_its_text():
    page = {"lines": [_line("text", "a sentence that runs on past the display", 100, 510, 1500, 555)]}
    assert merge.merge_page(page, _source_page(), TEX, {}) == 0
    assert page["lines"][0]["text"] == "a sentence that runs on past the display"


def test_a_display_written_on_its_paragraphs_line_takes_no_prose_line():
    """The author wrote the display on the source line of its paragraph, or on one line of its own after it: TeX ends
    the paragraph above at the display's opening line, so that line's box is the paragraph's. A prose line inside it is
    not the display, and no prose line is folded away into it."""
    tex = "Some prose before. The space spanned by \\[ f(g)=\\varphi g(v). \\] and some more prose.\n"
    src = {"page_height": 2750, "lines": [_line("text", "", 100, 400, 1500, 640, source_line=1)]}
    page = {"lines": [_line("text", "Some prose before. The space spanned by", 100, 400, 1500, 440),
                      _line("text", "f(g)=φg(v).", 600, 500, 1000, 540),
                      _line("text", "and some more prose.", 100, 600, 1500, 640)]}
    before = [l["text"] for l in page["lines"]]
    assert merge.merge_page(page, src, tex, {}) == 0
    assert [l["text"] for l in page["lines"]] == before


def test_a_one_line_display_gives_a_prose_line_no_box():
    tex = "There exists a constant such that for any n\n\\[ \\|1_A\\|_2^2 \\le \\mu(A)^2 \\]\nholds.\n"
    src = {"page_height": 2750, "lines": [_line("text", "", 100, 400, 1500, 560, source_line=2)]}
    page = {"lines": [_line("text", "There exists a constant such that for any n", 100, 400, 1500, 440)]}
    assert merge.merge_page(page, src, tex, {}) == 0
    assert page["lines"][0]["text"] == "There exists a constant such that for any n"


def test_a_box_far_taller_than_the_displays_rows_takes_no_prose():
    """SyncTeX gives a display's closing line a box of paragraph material too (645 px on a page of 44 px lines); the
    prose lines inside it are not the display's and are not folded away."""
    tex = "Prose.\n$$\n\\Phi = \\{(f_Z(x), v(\\ell))\\}.\n$$\nMore prose.\n"
    src = {"page_height": 2750, "lines": [_line("text", "", 319, 1714, 1806, 2359, source_line=4)]}
    page = {"lines": [_line("text", "The lemma now follows from (19), (20), (21), and (22).", 319, 1720, 1301, 1762),
                      _line("text", "In this section we will relate the objects", 319, 1800, 1806, 1844),
                      _line("text", "most D. Let Z be a set", 319, 1900, 1806, 1944)]}
    before = [l["text"] for l in page["lines"]]
    assert merge.merge_page(page, src, tex, {}) == 0
    assert [l["text"] for l in page["lines"]] == before


def test_a_display_whose_body_is_on_the_next_page_takes_no_footnote():
    """TeX ships a page out while it reads the closing line of a display set on the next page, so that line's box on
    this page is the footnotes and the footer (2397-2604 px), over the footnote's own source line. A box on a source
    line outside every display is not the display's: the footnote line keeps its text, and the lines below it stay."""
    tex = "A footnote's text.\nprose\n\\begin{equation}\n\\deg(f) = O(\\widetilde{\\deg}(f)^6),\n\\end{equation}\n"
    src = {"page_height": 2750, "lines": [_line("text", "", 250, 2397, 1876, 2511, source_line=1),
                                          _line("text", "", 250, 2397, 1875, 2604, source_line=5)]}
    page = {"lines": [_line("text", "1This means that for total functions, quantum query algorithms", 293, 2395, 1876, 2432),
                      _line("text", "a polynomial factor. On the other hand, for partial functions", 250, 2433, 1876, 2470),
                      _line("text", "and even larger speedups are possible.", 250, 2476, 784, 2508)]}
    before = [l["text"] for l in page["lines"]]
    assert merge.merge_page(page, src, tex, {}) == 0
    assert [l["text"] for l in page["lines"]] == before


def test_a_page_tall_box_outside_the_displays_refuses_none():
    """The line where TeX ships the page out lies outside every display and carries a box over the whole page (162-2292
    px): it says nothing about one display, and the flattened display under it still takes the author's."""
    src = _source_page()
    src["lines"].append(_line("text", "", 100, 162, 1500, 2292, source_line=1))
    src["lines"][0]["source_line"] = 1
    page = {"lines": [_line("text", "Some prose before the display.", 100, 400, 1500, 440),
                      _line("text", "Fq=14∑i,j∣Qij∣2", 510, 505, 1090, 555),
                      _line("text", "Some prose after it.", 100, 600, 1500, 640)]}
    assert merge.merge_page(page, src, TEX, {}) == 1
    assert page["lines"][1]["drill"]["merged"] == "latexin display"
