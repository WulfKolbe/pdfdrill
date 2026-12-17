r"""A left brace whose pieces stand beside two or more lines is one `cases` display.

A `cases` brace is a stack of pieces in one column, one beside each case line, so each piece went to the line on its
baseline and read alone: 2002.06055 p62 read `\underline{a}_j = \{`, two `\{` and the two cases as five records.
`to_lines_json` notes the page's brace stacks; `join_aligned_rows` joins the lead and the lines beside a stack into
`lead \begin{cases} .. & .. \\ .. \end{cases}`. The records are 2002.06055 p62's, as `to_lines_json` writes them."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


def _rec(i, typ, text, x, y, w, h):
    return {"id": f"r{i}", "type": typ, "text": text, "text_display": text,
            "region": {"top_left_x": x, "top_left_y": y, "width": w, "height": h}}


def _page(braces):
    lines = [
        _rec(1, "text", r"$\bullet$ for each 1 $\leq j \leq n,$", 614, 2201, 294, 35),
        _rec(2, "math", "\\[\n\\underline{a}_{j} = \\{\n\\]", 855, 2298, 84, 44),
        _rec(3, "math", "\\[\n\\{\n\\]", 917, 2264, 21, 18),
        _rec(4, "math", "\\[\n\\{\\emptyset\\hspace{5.37em}\\text{if}\\;k_{j} = 0;\n\\]", 917, 2333, 350, 39),
        _rec(5, "math", "\\[\n\\{\n\\]", 917, 2350, 21, 18),
        _rec(6, "math", "\\[\n\\bigl(\\underline{a}_{1}^{j}, \\ldots , \\underline{a}_{k_{j}}^{j} \\bigr)\\quad"
                        "\\text{if}\\;k_{j} > 0,\n\\]", 938, 2260, 329, 63),
    ]
    page = {"page": 1, "lines": lines}
    if braces:
        page["_braces"] = [[917.1, 2246.7, 938.3, 2379.1, "left", 34.6]]
    return {"pages": [page]}


def test_the_lead_and_the_lines_beside_the_brace_are_one_cases_display():
    out = dm.join_aligned_rows(_page(True))["pages"][0]
    texts = [" ".join(r["text"].split()) for r in out["lines"]]
    assert texts == [r"$\bullet$ for each 1 $\leq j \leq n,$",
                     r"\[ \underline{a}_{j} = \begin{cases}\bigl(\underline{a}_{1}^{j}, \ldots , "
                     r"\underline{a}_{k_{j}}^{j} \bigr) & \text{if}\;k_{j} > 0, \\ \emptyset & \text{if}\;k_{j} = 0;"
                     r"\end{cases} \]"]
    assert "_braces" not in out
    r = out["lines"][1]["region"]
    assert (r["top_left_x"], r["top_left_x"] + r["width"]) == (855, 1267)


def test_without_a_noted_stack_nothing_is_joined():
    out = dm.join_aligned_rows(_page(False))["pages"][0]
    assert not any("cases" in r["text"] for r in out["lines"])


def test_a_maths_lead_without_delimiters_stays_maths():
    # the C route's reading replaces a display's text by its own, here without `\[ \]`: still maths, no `\text`
    data = _page(True)
    data["pages"][0]["lines"][1]["text"] = "aj = "
    out = dm.join_aligned_rows(data)["pages"][0]
    assert out["lines"][1]["text"].startswith(r"\[ aj = \begin{cases}")
