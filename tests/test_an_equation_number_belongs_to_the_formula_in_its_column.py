"""An equation number belongs to the formula in its own column.

On a two-column page the pairing took the number nearest by height alone, so a
formula could take the number of the formula beside it in the other column:
lib:5d5336d78d87 p5 printed (5) and (9) swapped, and 21 of 1,672 numbers on a
line of their own in 898 library files came from the other column
(docmodel-d3). The same page lost (10): the left column's (7) stood at the
height of the right column's two-row `gathered`, which then faced three
numbers for two rows and did not split. All content here is invented.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from docmodel.base_module import ModuleConfig                # noqa: E402
from docmodel.core import Document                           # noqa: E402
from docmodel.modules.equation import EquationProcessor      # noqa: E402
from docmodel.modules.page import ingest_lines_json          # noqa: E402


def _r(x, y, w, h):
    return {"top_left_x": x, "top_left_y": y, "width": w, "height": h}


def _items():
    doc = Document()
    ingest_lines_json(doc, {"pages": [{"page": 1, "image_id": "im-01", "lines": [
        # left column: a formula and its number at the column's right edge
        {"id": "a", "type": "math", "region": _r(380, 505, 430, 60), "text": r"\[ p(u) = w \]"},
        {"id": "n5", "type": "equation_number", "region": _r(980, 500, 40, 36), "text": "(5)"},
        # right column: by height alone this formula is nearer to (5) than its own (9)
        {"id": "b", "type": "math", "region": _r(1360, 490, 320, 60), "text": r"\[ e(i) = m \]"},
        {"id": "n9", "type": "equation_number", "region": _r(1900, 530, 40, 36), "text": "(9)"},
        # left column again, at the height of the right column's two-row block
        {"id": "c", "type": "math", "region": _r(430, 1075, 340, 110), "text": r"\[ q = r \]"},
        {"id": "n7", "type": "equation_number", "region": _r(980, 1130, 40, 36), "text": "(7)"},
        {"id": "d", "type": "math", "region": _r(1340, 1140, 360, 220),
         "text": r"\[ \begin{gathered} f(s) = t, \\ g(s) = v, \end{gathered} \]"},
        {"id": "n10", "type": "equation_number", "region": _r(1885, 1160, 54, 39), "text": "(10)"},
        {"id": "n11", "type": "equation_number", "region": _r(1885, 1290, 54, 34), "text": "(11)"},
    ]}]})
    m = EquationProcessor(ModuleConfig(title="E", classname="E", proc_order=0), "T")
    return m.find_items(doc)


def test_each_formula_takes_the_number_in_its_own_column():
    got = {(it["latex"].strip()[:4], it["refnum"]) for it in _items()}
    assert ("p(u)", "5") in got and ("e(i)", "9") in got, got
    assert ("q = ", "7") in got, got


def test_a_two_row_block_splits_with_the_numbers_of_its_own_column():
    got = [it["refnum"] for it in _items()]
    assert "10" in got and "11" in got, got


def test_a_stated_column_decides_before_distance():
    # a left-aligned formula ends far from its own number at the column's edge,
    # nearer to the formula of the other column
    doc = Document()
    ingest_lines_json(doc, {"pages": [{"page": 1, "image_id": "im-01", "lines": [
        {"id": "a", "type": "math", "column": 1, "region": _r(230, 834, 397, 39), "text": r"\[ w = x \]"},
        {"id": "n4", "type": "equation_number", "column": 1, "region": _r(982, 829, 45, 39), "text": "(4)"},
        {"id": "b", "type": "math", "column": 2, "region": _r(1143, 761, 198, 105), "text": r"\[ y = z \]"},
        {"id": "n6", "type": "equation_number", "column": 2, "region": _r(1895, 795, 47, 39), "text": "(6)"},
    ]}]})
    m = EquationProcessor(ModuleConfig(title="E", classname="E", proc_order=0), "T")
    got = {it["latex"].strip()[:5]: it["refnum"] for it in m.find_items(doc)}
    assert got.get("w = x") == "4" and got.get("y = z") == "6", got
