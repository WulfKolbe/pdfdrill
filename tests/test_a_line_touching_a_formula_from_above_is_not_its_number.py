"""A line that touches a formula from above is not its number.

The column rule ranks a number within the formula's height by horizontal
distance. The height had 20 units of slack, so a line typed as an equation
number that ended at the formula's top edge, standing over the formula
(distance 0), beat the formula's own number printed beside it: a formula
took the output line above it instead of its (57) on a library page.
All content here is invented.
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


def test_the_number_beside_the_formula_wins_over_the_line_above_it():
    doc = Document()
    ingest_lines_json(doc, {"pages": [{"page": 1, "image_id": "im-01", "lines": [
        {"id": "a", "type": "math", "region": _r(390, 500, 500, 100), "text": r"\[ k = h(z) \]"},
        {"id": "n3", "type": "equation_number", "region": _r(310, 504, 66, 37), "text": "(3)"},
        # the line above formula b ends 2 units below b's top edge and stands over it
        {"id": "n4", "type": "equation_number", "region": _r(1300, 749, 300, 39), "text": "(4)"},
        {"id": "b", "type": "math", "region": _r(390, 786, 1070, 200), "text": r"\[ s = t + u \]"},
        {"id": "n5", "type": "equation_number", "region": _r(313, 790, 66, 37), "text": "(5)"},
    ]}]})
    m = EquationProcessor(ModuleConfig(title="E", classname="E", proc_order=0), "T")
    got = {it["latex"].strip()[:5]: it["refnum"] for it in m.find_items(doc)}
    assert got.get("s = t") == "5", got
    assert got.get("k = h") == "3", got
