r"""An `aligned` whose first cell is empty compiles when mathtools is loaded.

Under mathtools v1.31 (TeX Live 2026) `\begin{aligned}&a\\&b\cdots` is
"Missing control sequence inserted" -- inline or display, with or without a
`\label`. It took 3 of the 10 pdfreader readings xelatex still refused over
docmodel-d3's 250 library files, on bodies that use a mathtools command and so
load it. An empty group in the empty first cell typesets nothing.

The content below is invented.
"""
import shutil
import subprocess

import pytest

from docmodel import DocObject, Document
from docops.base import OperatorConfig
from docops.projectors import latex_pipeline as LP
from docops.projectors.latex import LaTeXProjector

BODY = r"\begin{aligned}&\beta>\\&0.29\\&0.30\cdots=1/2\sqrt{e}\end{aligned}"


def test_an_empty_first_cell_gets_an_empty_group():
    assert LP.guard_aligned_lead(BODY).startswith(r"\begin{aligned}{}&\beta")
    assert LP.guard_aligned_lead(r"\begin{aligned}a&=1") == r"\begin{aligned}a&=1"
    assert LP.guard_aligned_lead(r"\begin{aligned}{}&a") == r"\begin{aligned}{}&a"


@pytest.mark.skipif(shutil.which("xelatex") is None, reason="xelatex not installed")
def test_it_compiles_with_mathtools_loaded(tmp_path):
    doc = Document()
    doc.add(DocObject(type="Paragraph", props={"text": r"Let \(w \coloneqq v\) and \(" + BODY + r"\).",
                                               "flow_index": 0}))
    doc.add(DocObject(type="Equation", props={"latex": BODY, "flow_index": 1}))
    tex = LaTeXProjector(OperatorConfig(op="projector", classname="LaTeXProjector",
                                        params={"transclude": False})).project(doc)
    assert "mathtools" in tex.split(r"\begin{document}")[0]
    (tmp_path / "d.tex").write_text(tex)
    r = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "d.tex"],
                       cwd=tmp_path, capture_output=True, timeout=240)
    log = (tmp_path / "d.log").read_text(errors="replace")
    assert r.returncode == 0, [l for l in log.splitlines() if l.startswith("!")]
