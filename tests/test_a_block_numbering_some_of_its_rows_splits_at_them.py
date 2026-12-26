r"""A block that numbers some of its rows splits at them.

A derivation set as one three-row `aligned` printed two numbers, beside its
second and third rows. `numbered_rows` asks for as many rows as numbers, found
3 against 2, left the block whole, and the second number was lost
(docmodel-d3). Each number now takes the row at its height; the rows before a
numbered row go with it. All content here is invented.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from docmodel.base_module import ModuleConfig                # noqa: E402
from docmodel.core import Document                           # noqa: E402
from docmodel.modules.equation import EquationProcessor, grouped_rows   # noqa: E402
from docmodel.modules.page import ingest_lines_json          # noqa: E402

BLOCK = r"\[ \begin{aligned} f(q) & = g(q) + h \\ & = k\, q \\ & \propto q \end{aligned} \]"


def _r(x, y, w, h):
    return {"top_left_x": x, "top_left_y": y, "width": w, "height": h}


def _items(n1_y, n2_y):
    doc = Document()
    ingest_lines_json(doc, {"pages": [{"page": 1, "image_id": "im-01", "lines": [
        {"id": "a", "type": "math", "column": 1, "region": _r(220, 380, 790, 300), "text": BLOCK},
        {"id": "n7", "type": "equation_number", "column": 1, "region": _r(975, n1_y, 60, 44), "text": "(7)"},
        {"id": "n8", "type": "equation_number", "column": 1, "region": _r(975, n2_y, 60, 44), "text": "(8)"},
    ]}]})
    m = EquationProcessor(ModuleConfig(title="E", classname="E", proc_order=0), "T")
    return m.find_items(doc)


def test_each_number_takes_the_rows_up_to_its_own():
    got = {it["refnum"]: it["latex"] for it in _items(548, 638)}
    assert set(got) == {"7", "8"}, got
    assert "g(q)" in got["7"] and "k" in got["7"] and "propto" not in got["7"], got
    assert "propto" in got["8"] and "g(q)" not in got["8"], got


def test_two_numbers_on_one_row_leave_the_block_whole():
    assert grouped_rows(BLOCK, [560.0, 570.0], _r(220, 380, 790, 300)) == []


def test_a_row_break_inside_braces_is_no_row():
    # the `\\` of a \substack belongs to the stack: 4 rows for 4 numbers
    tex = (r"\[ \begin{aligned} p & = q \\ & = \sum_{\substack{u = v \\ w \in W}} r \\ "
           r"& = s \\ & = t \end{aligned} \]")
    from docmodel.modules.equation import alignment_rows
    assert len(alignment_rows(tex)) == 4


def test_a_tall_row_takes_more_of_the_box():
    # five rows, all but the first tall; the first number stands beside row 2
    tex = (r"\[ \begin{aligned} a & = b \\ d & = \frac{e}{f} \\ g & = \sum_i h_i \\ "
           r"k & = \int l \\ m & = \frac{n}{o} \end{aligned} \]")
    box = _r(200, 1000, 800, 450)
    # y 1090 stands on the edge of two equal bands (90 each) and names no row
    # there; in the weighted bands (50, then 100 each) it is row 2
    got = grouped_rows(tex, [1090.0, 1400.0], box)
    assert len(got) == 2 and "frac{e}{f}" in got[0] and "sum" not in got[0], got
    # y 1080: row 1 by equal bands, row 2 by weighted ones -- a doubt, so whole
    assert grouped_rows(tex, [1080.0, 1400.0], box) == []
