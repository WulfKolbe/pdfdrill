"""A number line printed twice at one place is paired the same way on every run.

`_split_plan` sorted the numbers beside a multi-row equation as whole tuples
`(y, text, anchor id)`. Anchor ids are random, so two identical number lines
at the same height were ordered by chance: docmodel-d3 built one reading 12
times and got three different models. The order is now position, then text,
then the stream's own order. All content here is invented.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from docmodel.base_module import ModuleConfig                # noqa: E402
from docmodel.core import Document                           # noqa: E402
from docmodel.modules.equation import EquationProcessor      # noqa: E402
from docmodel.modules.page import ingest_lines_json          # noqa: E402


def _plan():
    doc = Document()
    box = {"top_left_x": 0, "width": 400, "top_left_y": 100, "height": 80}
    num = {"top_left_x": 500, "width": 30, "top_left_y": 120, "height": 20}
    ingest_lines_json(doc, {"pages": [{"page": 1, "image_id": "im-01", "lines": [
        {"id": "l0", "type": "math", "region": box,
         "text": r"\begin{aligned} a &= b \\ c &= d \end{aligned}"},
        {"id": "l1", "type": "equation_number", "text": "(4)", "region": dict(num)},
        {"id": "l2", "type": "equation_number", "text": "(4)", "region": dict(num)},
    ]}]})
    stream = doc.stream(EquationProcessor.LINES_STREAM)
    m = EquationProcessor(ModuleConfig(title="E", classname="E", proc_order=0), "T")
    plan = m._split_plan(stream.anchors, stream)
    index = {getattr(a, "id", a): n for n, a in enumerate(stream.anchors)}
    return [[index[na] for (_t, na, _r, _b) in rows] for rows in plan.values()]


def test_the_twins_keep_the_stream_order_on_every_build():
    plans = {str(_plan()) for _ in range(24)}
    assert plans == {"[[1, 2]]"}
