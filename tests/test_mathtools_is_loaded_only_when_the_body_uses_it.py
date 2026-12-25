r"""mathtools is loaded only when the body uses one of its commands.

Loaded always, it made xelatex refuse every `equation` that holds an
`aligned` with a leading `&` and a `\label`: "Missing control sequence
inserted" at the next `\cdots`, `\exp` or `\log` (TeX Live 2026, mathtools
v1.31) -- 10 of the 40 pdfreader readings refused over docmodel-d3's 250
library files. amsmath alone compiles them. The content below is invented.
"""
import shutil
import subprocess

import pytest

from docmodel import DocObject, Document
from docops.base import OperatorConfig
from docops.projectors.latex import LaTeXProjector

ALIGNED = r"\begin{aligned}&x\\&y\cdots=1\end{aligned}"


def _project(latex):
    doc = Document()
    doc.add(DocObject(type="Equation", props={"latex": latex, "flow_index": 0}))
    return LaTeXProjector(OperatorConfig(op="projector", classname="LaTeXProjector")).project(doc)


def test_an_aligned_display_does_not_load_mathtools():
    assert "mathtools" not in _project(ALIGNED)


def test_a_mathtools_command_loads_it():
    assert "mathtools" in _project(r"a \coloneqq b")
    assert "mathtools" in _project(r"\begin{dcases} a & b \end{dcases}")


@pytest.mark.skipif(shutil.which("xelatex") is None, reason="xelatex not installed")
def test_the_aligned_display_compiles(tmp_path):
    (tmp_path / "d.tex").write_text(_project(ALIGNED))
    r = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "d.tex"],
                       cwd=tmp_path, capture_output=True, timeout=240)
    log = (tmp_path / "d.log").read_text(errors="replace")
    assert r.returncode == 0, [l for l in log.splitlines() if l.startswith("!")]
