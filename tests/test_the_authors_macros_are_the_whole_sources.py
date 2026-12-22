"""The author's macros are the WHOLE source's: the preamble's, the local style files it loads, and the ones defined
after `\\begin{document}`.

`mergesource` has read them all since e3a9325d. `injectlatex` read the preamble alone (`extract_macros`), and the
source model the preamble with its local files. Measured on 40 outside documents: up to 514 formulas used a macro
from the author's own .sty, up to 2503 one defined in the body (one paper alone, 2053).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfdrill import commands as C
from pdfdrill import latex_source as ls

_STY = r"""
\newcommand{\Rn}{\mathbb{R}^{n}}
"""

_TEX = r"""
\documentclass{article}
\usepackage{amssymb}
\usepackage{mystyle}
\begin{document}
\newcommand{\Sy}{\mathcal{S}}
We write
\begin{equation}
\Rn \supset \Sy \cap \Sy
\end{equation}
\end{document}
"""


def _source(d: Path) -> Path:
    (d / "mystyle.sty").write_text(_STY, encoding="utf-8")
    tex = d / "paper.tex"
    tex.write_text(_TEX, encoding="utf-8")
    return tex


def _equation_latex(objs) -> list[str]:
    return [(o.get("props") or {}).get("latex", "") for o in objs if o["type"] == "Equation"]


def test_the_source_model_expands_a_macro_the_body_defines(tmp_path):
    doc = ls.build_source_model(str(_source(tmp_path)), bibkey="T")
    eqs = [o.props.get("latex", "") for o in doc.objects.values() if o.type == "Equation"]
    assert len(eqs) == 1, eqs
    assert r"\mathcal{S}" in eqs[0] and r"\Sy" not in eqs[0], eqs[0]
    assert r"\mathbb{R}" in eqs[0] and r"\Rn" not in eqs[0], eqs[0]


def test_injectlatex_expands_a_style_file_macro_and_a_body_macro(tmp_path):
    from docmodel.core import Document, DocObject
    from pdfdrill.model_io import save_model
    pdf = tmp_path / "paper.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    _source(tmp_path)
    sc = C.Sidecar(pdf)
    sc.blob_dir.mkdir(parents=True, exist_ok=True)
    doc = Document(meta={"bibkey": "T"})
    doc.add(DocObject(type="Equation", props={"latex": r"\mathbb{R}^{n} \supset \mathcal{S} \cap \mathcal{S}"}))
    save_model(sc.blob_dir / "model.docmodel.json", doc)
    sc.mark(C.MODEL_BUILT, produced_by="model")
    sc.save()
    C.cmd_injectlatex(pdf)
    saved = json.loads((sc.blob_dir / "model.docmodel.json").read_text())
    objs = saved["objects"]
    objs = objs if isinstance(objs, list) else list(objs.values())
    tex = [(r.get("props") or {}).get("latex", "") for o in objs if o["type"] == "Equation"
           for r in (o.get("realizations") or []) if r.get("provenance") == "tex"]
    assert len(tex) == 1, tex
    assert r"\mathbb{R}" in tex[0] and r"\Rn" not in tex[0], tex[0]
    assert r"\mathcal{S}" in tex[0] and r"\Sy" not in tex[0], tex[0]


_LINKED = r"""
\documentclass{article}
\usepackage{amssymb}
\usepackage{hyperref}
\let\originalleft\left
\renewcommand{\left}{\mathopen{}\mathclose\bgroup\originalleft}
\begin{document}
\newcommand{\Aeight}{{\hyperref[eq-def]{\mathsf A_8}}}
\begin{equation}
\Aeight := \max\left\{ \log x , y \right\}
\end{equation}
\end{document}
"""


def test_an_expanded_formula_carries_no_link_and_no_renewed_left(tmp_path):
    # outside lib:7d150bd2f751 p84: the author wraps symbols in links through body macros and renews `\left`;
    # injectlatex's expansion kept both and scored the display 0.272 against the page's reading (0.6 without)
    tex = tmp_path / "paper.tex"
    tex.write_text(_LINKED, encoding="utf-8")
    macros = ls.author_macros(_LINKED, str(tmp_path))
    assert "left" not in {k.lstrip("\\") for k in macros}
    got = ls.expand_math(r"\Aeight := \max\left\{ \log x , y \right\}", macros)
    assert "hyperref" not in got and "originalleft" not in got and r"\mathsf A_8" in got, got
    doc = ls.build_source_model(str(tex), bibkey="T")
    eqs = [o.props.get("latex", "") for o in doc.objects.values() if o.type == "Equation"]
    assert len(eqs) == 1 and "hyperref" not in eqs[0] and "originalleft" not in eqs[0], eqs
