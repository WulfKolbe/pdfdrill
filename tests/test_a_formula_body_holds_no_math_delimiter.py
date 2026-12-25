r"""A formula body holds no math delimiter of its own.

An Equation whose reading line was "\(V\)¯ :=" or ":= \(S,\)" printed
`\begin{equation}\(V\)¯ :=` and xelatex stopped with "Bad math environment
delimiter" (pdfreader readings, docmodel-d3's 250 library files). The body
already sits in math mode; a wrapping delimiter was stripped before, now one
inside goes too. The content below is invented.
"""
import shutil
import subprocess

import pytest

from docmodel import DocObject, Document
from docops.base import OperatorConfig
from docops.projectors.latex import LaTeXProjector
from docops.projectors.latex_pipeline import sanitize_math


def test_inner_delimiters_go_and_row_skips_stay():
    assert "\\(" not in sanitize_math(r"\(W\) :=") and "\\)" not in sanitize_math(r":= \(T,\)")
    assert sanitize_math(r"a\\[2pt]b") == r"a\\[2pt]b"
    assert sanitize_math(r"\left( x \right) \{a\}") == r"\left( x \right) \{a\}"


@pytest.mark.skipif(shutil.which("xelatex") is None, reason="xelatex not installed")
def test_the_display_compiles(tmp_path):
    doc = Document()
    doc.add(DocObject(type="Equation", props={"latex": r"\(W\) :=", "flow_index": 0}))
    tex = LaTeXProjector(OperatorConfig(op="projector", classname="LaTeXProjector",
                                        params={"transclude": False})).project(doc)
    (tmp_path / "d.tex").write_text(tex)
    r = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "d.tex"],
                       cwd=tmp_path, capture_output=True, timeout=240)
    log = (tmp_path / "d.log").read_text(errors="replace")
    assert r.returncode == 0, [l for l in log.splitlines() if l.startswith("!")]
