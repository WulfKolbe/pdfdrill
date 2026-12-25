r"""What MathPix's own LaTeX assumes, the projection provides or defuses.

16 of 103 MathPix readings gave a .tex xelatex refused (docmodel-d3's 250
library files, tools/xelatex_refusals.py). Five causes were the projection's:

- `bm` loaded always: its `\boldsymbol` breaks amsmath's on
  `\boldsymbol{\operatorname{Re}}` ("Improper alphabetic constant");
- `\captionsetup` and `\includegraphics[max width=...]` need `caption` and
  `adjustbox[export]`, which MathPix's own template loads;
- a row that begins with `[` after `\midrule` or a row end `\\` was read as a
  length ("Illegal unit of measure");
- `\includegraphics{https://...}` -- xelatex needs a local file;
- `\caption` outside a float.

The content below is invented.
"""
import shutil
import subprocess

import pytest

from docmodel import DocObject, Document
from docops.base import OperatorConfig
from docops.projectors import latex_pipeline as LP
from docops.projectors.latex import LaTeXProjector


def _project(*paras, eq=None):
    doc = Document()
    for i, t in enumerate(paras):
        doc.add(DocObject(type="Paragraph", props={"text": t, "flow_index": i}))
    if eq:
        doc.add(DocObject(type="Equation", props={"latex": eq, "flow_index": len(paras)}))
    return LaTeXProjector(OperatorConfig(op="projector", classname="LaTeXProjector",
                                         params={"transclude": False})).project(doc)


def test_bm_only_for_a_body_that_writes_bm():
    assert "bm}" not in _project(eq=r"\boldsymbol{\operatorname{Re}}(x)")
    assert ",bm}" in _project(eq=r"\bm{x}")


def test_a_bracket_row_after_a_rule_or_a_row_end_is_not_a_length():
    t = "\\midrule\n [1] & a \\\\\n [11] & b \\\\[2pt] c"
    assert LP.guard_rule_brackets(t) == "\\midrule\\relax\n [1] & a \\\\\\relax\n [11] & b \\\\[2pt] c"


def test_a_url_graphic_goes_and_a_caption_outside_a_float_is_text():
    t = (r"\begin{figure}\includegraphics[max width=\textwidth]{https://cdn.example/a.jpg}"
         r"\caption{Fig. 1: a loom}\end{figure} after \captionsetup{labelformat=empty}\caption{Table 2: warp}")
    out = LP.guard_floats(t)
    assert "https://" not in out and r"\caption{Fig. 1: a loom}" in out, out
    assert out.endswith(" after Table 2: warp"), out


def test_the_packages_mathpix_assumes_are_loaded():
    tex = _project(r"\begin{figure}\includegraphics[max width=\textwidth]{a.png}"
                   r"\captionsetup{labelformat=empty}\caption{Fig. 1}\end{figure}")
    assert r"\usepackage{caption}" in tex and r"\usepackage[export]{adjustbox}" in tex


@pytest.mark.skipif(shutil.which("xelatex") is None, reason="xelatex not installed")
def test_it_compiles(tmp_path):
    tex = _project(r"\begin{figure}\includegraphics[max width=\textwidth]{https://cdn.example/a.jpg}"
                   r"\captionsetup{labelformat=empty}\caption{Fig. 1: a loom}\end{figure}",
                   eq=r"\boldsymbol{\operatorname{Re}}(x)")
    (tmp_path / "d.tex").write_text(tex)
    r = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "d.tex"],
                       cwd=tmp_path, capture_output=True, timeout=240)
    log = (tmp_path / "d.log").read_text(errors="replace")
    assert r.returncode == 0, [l for l in log.splitlines() if l.startswith("!")]
