r"""A display row that ends in a relation goes on in the row under it, also a little further down than its own height.

A page set `x_1 \cdot x_2 =` over two rows of fractions, 22 px of white below a row 21 px high: the white was more
than the row's height and the open row stood as a display of its own. A row that ends open keeps 1.5 times its
height; a closed row keeps its own."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


def _rec(i, typ, text, x, y, w, h, rels=None):
    r = {"id": f"r{i}", "type": typ, "text": text, "text_display": text,
         "region": {"top_left_x": x, "top_left_y": y, "width": w, "height": h}}
    if rels is not None:
        r["_rels"] = rels
    r["_row"] = [y / 3.47, 10.0]         # the row's baseline and text size, as `to_lines_json` notes them
    return r


def _page(first):
    return {"pages": [{"page": 1, "px_per_pt": 3.47, "lines": [
        _rec(1, "math", "\\[\n" + first + "\n\\]", 243, 931, 117, 21, [[333.8, 360.7]]),
        _rec(2, "math", "\\[\n(x_{1} + \\frac{1}{2} y_{1}^{2})\n\\]", 243, 974, 973, 44, []),
    ]}]}


def test_an_open_row_goes_on():
    out = dm.join_aligned_rows(_page(r"\mathbf{x}_{1} \cdot \mathbf{x}_{2} ="))["pages"][0]["lines"]
    assert len(out) == 1 and "aligned" in out[0]["text"], [r["text"] for r in out]


def test_a_closed_row_that_far_down_stays_apart():
    out = dm.join_aligned_rows(_page(r"\mathbf{x}_{1} \cdot \mathbf{x}_{2} = y"))["pages"][0]["lines"]
    assert len(out) == 2
