r"""Four more shapes from MathPix readings that xelatex refused (docmodel-d3's
250 library files), each from the projection, not from the reading:

- a footnote opened three paragraphs earlier ends in a lone `}`: a `{` put in
  front opened a group across `\end{itemize}` -- the `}` is dropped instead;
- a footnote or margin note keeps the list it came in, or starts with `\\`;
- a table cell holds a whole `\[ \begin{aligned} ... \]`: unwrapping the
  `aligned` left its `&` loose in the tabular;
- `\caption{\section*{...}}`, and MathPix's `\Perp`.

The content below is invented.
"""
import shutil
import subprocess

import pytest

from docmodel import DocObject, Document
from docops.base import OperatorConfig
from docops.projectors import latex as L
from docops.projectors import latex_pipeline as LP
from docops.projectors.latex import LaTeXProjector


def test_a_close_brace_that_matches_nothing_is_dropped_not_balanced_in_front():
    assert L._balance_braces("it.\n\\end{itemize}\n}") == "it.\n\\end{itemize}\n"
    assert L._balance_braces(r"a \} b}") == r"a \} b"
    assert L._balance_braces("x{y") == "x{y}"
    # `\\` is a row break: the `{` after it is real and the `}` matches it
    assert L._balance_braces(r"E_{k}\\{}_{k} f") == r"E_{k}\\{}_{k} f"
    assert L._balance_braces(r"a \\} b") == r"a \\ b"


def test_a_note_body_has_no_list_and_no_leading_line_break():
    assert L._note_body(r" \begin{itemize} \item[] \({ }^{7}\) For a loom.") == r"\({ }^{7}\) For a loom."
    assert L._note_body(r"\\ \({ }^{1}\) Weaving Lab") == r"\({ }^{1}\) Weaving Lab"
    assert L._note_body(r"warp \\ weft") == r"warp \\ weft"


def test_a_display_in_a_cell_is_set_inline_with_its_alignment_intact():
    out = L._cell_tex("\\[\n\\begin{aligned}\n& V(x)=a \\\\\n& w=b\n\\end{aligned}\n\\]")
    assert out == r"\(\displaystyle \begin{aligned} & V(x)=a \\ & w=b \end{aligned}\)", out
    assert L._cell_tex(r"warp \\ weft & yarn") == r"warp   weft \& yarn"


def test_a_heading_in_a_caption_keeps_only_its_words():
    assert LP.guard_floats(r"\begin{figure}\caption{\section*{Yarn Sales}}\end{figure}") == \
        r"\begin{figure}\caption{Yarn Sales}\end{figure}"


def _doc():
    doc = Document()
    doc.add(DocObject(type="Paragraph", props={"text": r"Warp \(A \Perp B\) weft.", "flow_index": 0}))
    doc.add(DocObject(type="Paragraph", props={"text": "\\begin{itemize}\n\\item[] Notes on", "flow_index": 1}))
    doc.add(DocObject(type="Paragraph", props={"text": "it.\n\\end{itemize}\n}", "flow_index": 2}))
    doc.add(DocObject(type="Table", props={"flow_index": 3, "cells": [
        {"row": 0, "col": 0, "text": "TD"},
        {"row": 0, "col": 1, "text": "\\[\n\\begin{aligned}\n& V=a \\\\\n& w=b\n\\end{aligned}\n\\]"}]}))
    return doc


@pytest.mark.skipif(shutil.which("xelatex") is None, reason="xelatex not installed")
def test_it_compiles(tmp_path):
    tex = LaTeXProjector(OperatorConfig(op="projector", classname="LaTeXProjector",
                                        params={"transclude": False})).project(_doc())
    assert r"\providecommand{\Perp}" in tex
    (tmp_path / "d.tex").write_text(tex)
    r = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "d.tex"],
                       cwd=tmp_path, capture_output=True, timeout=240)
    log = (tmp_path / "d.log").read_text(errors="replace")
    assert r.returncode == 0, [l for l in log.splitlines() if l.startswith("!")]
