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
