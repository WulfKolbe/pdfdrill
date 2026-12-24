r"""A LaTeX text without boxes goes into a reading's lines by its letters (T-0214, the scan route).

A provider's LaTeX export of a scan has the content and no geometry; the reading of the scan has the geometry and
garbled content. Every fixture here is invented: two pages, the reading's prose misspelt the way a scan reader
misspells it, its maths unusable.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfdrill.latexin import byletters as B


def _ln(i, typ, text, y, h=40):
    return {"id": i, "type": typ, "text": text,
            "region": {"top_left_x": 100, "top_left_y": y, "width": 1500, "height": h}}


def _reading():
    p1 = [_ln("a1", "page_info", "Wendel, on rings", 50),
          _ln("a2", "text", "Let us consider a rlng whose units forrn", 200),
          _ln("a3", "text", "a group, and write", 260),
          _ln("a4", "math", "\\(x_{j}^{-}=..\\)", 330),
          _ln("a5", "math", "\\(+ g ..\\)", 380),
          _ln("a6", "text", "for its norm. Then we find the forrnula", 450),
          _ln("a7", "math", "1. \\(Nx = ..\\)", 510),
          _ln("a8", "text", "which closes the flrst part and the", 580),
          _ln("a9", "math", "\\(\\sum ..\\)", 640)]
    p2 = [_ln("b1", "text", "Wendel, on rlngs", 50),
          _ln("b2", "text", "2", 55),
          _ln("b3", "text", "second part opens here with a new clairn", 200)]
    return {"pages": [{"page": 1, "lines": p1}, {"page": 2, "lines": p2}]}


TEX = r"""Let us consider a ring whose units form a group, and write

$$
\begin{aligned}
& x_{j}=y_{j}+z_{j} \\
& +g_{j}
\end{aligned}
$$

for its norm. Then we find the formula 1. $N x=x \bar{x}$ which closes the first part and the

$$
\sum_{i=1}^{n} a_{i}
$$

second part opens here with a new claim
"""


def _out():
    out, counts = B.place(TEX, _reading())
    lines = {l["id"]: l for p in out["pages"] for l in p["lines"]}
    return out, counts, lines


def test_prose_takes_the_latex_words_in_the_readings_lines():
    _, _, L = _out()
    assert L["a2"]["text"] == "Let us consider a ring whose units form"
    assert L["a3"]["text"] == "a group, and write"
    assert L["b3"]["text"] == "second part opens here with a new claim"
    assert L["a2"]["region"]["top_left_y"] == 200 and L["a2"]["source"] == "latex"


def test_a_display_over_two_lines_is_one_line_with_both_regions():
    _, _, L = _out()
    assert "a5" not in L
    d = L["a4"]
    assert d["type"] == "math" and d["text"].startswith("\\[\\begin{aligned}")
    assert d["merged_ids"] == ["a5"]
    assert d["region"]["top_left_y"] == 330 and d["region"]["height"] == 380 + 40 - 330


def test_a_numbered_display_written_inline_moves_to_its_own_line():
    _, _, L = _out()
    assert L["a6"]["text"] == "for its norm. Then we find the formula"
    assert L["a7"]["text"] == "1. \\(N x=x \\bar{x}\\)"


def test_a_display_does_not_take_the_next_pages_running_head():
    """The display before the page break has one free line on its own page; the running head and page number of the
    next page, typed `text` by the reading, stay where they are with the reading's own text."""
    out, _, L = _out()
    assert L["a9"]["text"] == "\\[\\sum_{i=1}^{n} a_{i}\\]" and "merged_ids" not in L["a9"]
    assert L["b1"]["text"] == "Wendel, on rlngs" and L["b1"]["source"] == "reading"
    assert L["b2"]["source"] == "reading"
    assert [l["id"] for l in out["pages"][1]["lines"]] == ["b1", "b2", "b3"]


def test_page_furniture_keeps_the_readings_text_and_every_line_keeps_a_region():
    out, counts, L = _out()
    assert L["a1"]["text"] == "Wendel, on rings" and L["a1"]["source"] == "reading"
    assert all(l.get("region") for p in out["pages"] for l in p["lines"])
    assert counts["lines_in"] == 12 and counts["lines_out"] == 11 and counts["displays"] == 2


def test_the_reading_is_not_changed():
    r = _reading()
    before = repr(r)
    B.place(TEX, r)
    assert repr(r) == before
