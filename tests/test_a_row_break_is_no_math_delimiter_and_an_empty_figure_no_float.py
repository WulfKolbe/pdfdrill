r"""Two more refusals of projected pdfreader readings (docmodel-d3's 250
library files), both the projection's:

- in a matrix row `\\(1+b)` the `\\` is a row break; balance_math counted the
  `\(` it ends with as an open and appended a `\)` that closed nothing ("Bad
  math environment delimiter");
- a figure with no graphic and no caption became an empty `figure` float: 726
  on one document ran out of float slots ("Too many unprocessed floats").

The content below is invented.
"""
import shutil
import subprocess

import pytest

from docmodel import DocObject, Document
from docops.base import OperatorConfig
from docops.projectors import latex_pipeline as LP
from docops.projectors.latex import LaTeXProjector

ROW = r"or \(L=\begin{bmatrix}1&u\\(1+b)x&x\end{bmatrix},\)"


def test_a_row_break_before_a_parenthesis_opens_no_math():
    assert LP.balance_math(ROW) == ROW
    assert LP.balance_math(r"\(x") == r"\(x\)"
    assert LP.balance_math(r"a \\$x$ b") == r"a \\$x$ b"


def _project(doc):
    return LaTeXProjector(OperatorConfig(op="projector", classname="LaTeXProjector",
                                         params={"transclude": False})).project(doc)


def test_a_figure_with_no_graphic_and_no_caption_is_no_float():
    doc = Document()
    for i in range(3):
        doc.add(DocObject(type="Picture", props={"page": 1, "flow_index": i}))
    assert r"\begin{figure}" not in _project(doc)


@pytest.mark.skipif(shutil.which("xelatex") is None, reason="xelatex not installed")
def test_it_compiles(tmp_path):
    doc = Document()
    doc.add(DocObject(type="Paragraph", props={"text": ROW, "flow_index": 0}))
    for i in range(300):
        doc.add(DocObject(type="Picture", props={"page": 1, "flow_index": i + 1}))
    doc.add(DocObject(type="Paragraph", props={"text": "Warp and weft.", "flow_index": 400}))
    (tmp_path / "d.tex").write_text(_project(doc))
    r = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "d.tex"],
                       cwd=tmp_path, capture_output=True, timeout=240)
    log = (tmp_path / "d.log").read_text(errors="replace")
    assert r.returncode == 0, [l for l in log.splitlines() if l.startswith("!")]
