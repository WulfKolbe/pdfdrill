r"""latexout (T-0214): a table the merge gave the author's tabular is written into `pdfdrill latex` as that tabular,
macros expanded as TEXT, in a float with its caption; the packages it needs come with it; no author definition is
left. Measured on 19 merged pages of 20 outside documents: each case below was an xelatex error first."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from docmodel import DocObject, Document  # noqa: E402
from docops.base import OperatorConfig  # noqa: E402
from docops.projectors.latex import LaTeXProjector  # noqa: E402
from pdfdrill import latex_source  # noqa: E402
from pdfdrill.latexin import merge  # noqa: E402


def _project(props):
    doc = Document()
    doc.add(DocObject(type="Table", props=dict(props, flow_index=0)))
    return LaTeXProjector(OperatorConfig(op="projector", classname="LaTeXProjector")).project(doc)


def test_the_authors_tabular_is_written_in_a_float_with_its_packages():
    tab = r"""\begin{tabular}{lm{3cm}}
\toprule \makecell{Method\\name} & \CheckmarkBold \\ \bottomrule
\end{tabular}"""
    tex = _project({"page": 1, "latex_tabular": tab, "caption": "Table 2: Results.", "raw_text": "x"})
    body = tex[tex.index("\\begin{document}"):]
    assert tab in body and "\\begin{table}" in body and "\\caption{Results.}" in body
    assert "\\setcounter{table}{1}" in body               # LaTeX prints the page's "Table 2", once
    head = tex[:tex.index("\\begin{document}")]
    for pkg in ("array", "makecell", "bbding"):
        assert "\\usepackage{%s}" % pkg in head, pkg
    assert "\\ifdim\\wd0>\\linewidth" in body             # scaled only when wider than the line


def test_a_table_is_expanded_as_text_not_as_maths():
    macros = merge.author_macros(r"\newcommand{\nc}{\newcommand}\nc{\PPAD}{\textsf{PPAD}}", ".")
    assert "PPAD" in macros                                 # the alias is a \newcommand
    out = latex_source.expand_macros(r"{\tt \PPAD-hard} \ref{thm:a}", macros, fonts=False)
    assert out == r"{\tt \textsf{PPAD}-hard} \ref{thm:a}"
    assert "\\mathtt" in latex_source.expand_macros(r"{\tt x}", macros)    # maths keeps its normaliser


def test_an_alias_for_a_defining_command_is_written_out():
    pre = r"\let\nc\newcommand \def\rnc{\renewcommand} \nc{\a}{b}\rnc{\c}{d}\newcommand{\ncc}{x}"
    assert merge._unalias(pre).split() == [r"\newcommand{\a}{b}\renewcommand{\c}{d}\newcommand{\ncc}{x}"]


def test_model_reader_merged_names_mergesource_when_there_is_no_merged_reading(tmp_path):
    from pdfdrill.commands import cmd_model
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    out = str(cmd_model(pdf, reader="merged"))
    assert "x.merged.lines.json" in out and "pdfdrill mergesource x.pdf --source" in out
    assert not (tmp_path / "x.lines.json").exists()        # nothing read, nothing written


def test_a_diagrams_words_are_not_printed_as_its_latex():
    def one(code):
        doc = Document()
        doc.add(DocObject(type="Diagram", props={"page": 1, "flow_index": 0, "latex_code": code}))
        return LaTeXProjector(OperatorConfig(op="projector", classname="LaTeXProjector")).project(doc)
    words = one("UniMER\nNougat\nSyntax Error")
    # not the picture's words; with no graphic and no caption not an empty float either, a comment line
    # (an empty float queues: 726 on one reading ran out of float slots, 2026-12-25)
    assert "Syntax Error" not in words and "no local crop" in words and "\\begin{figure}" not in words
    assert r"\draw (0,0)--(1,1);" in one(r"\draw (0,0)--(1,1);")            # drawing code is still written


def test_a_figure_prints_the_number_the_page_prints():
    doc = Document()
    doc.add(DocObject(type="Diagram", props={"page": 1, "flow_index": 0, "caption": "Comparative results.",
                                             "kind": "Figure", "refnum": "5"}))
    tex = LaTeXProjector(OperatorConfig(op="projector", classname="LaTeXProjector")).project(doc)
    assert "\\setcounter{figure}{4}" in tex and "\\caption{Comparative results.}" in tex


def test_a_figure_includes_the_authors_image_relative_to_the_tex(tmp_path):
    (tmp_path / "p.crops").mkdir()
    (tmp_path / "p.crops" / "p1-graphic-l8.pdf").write_bytes(b"%PDF-1.4\n")
    tex_dir = tmp_path / "p.pdf.drill" / "latex"

    def one(crop):
        doc = Document()
        doc.add(DocObject(type="Diagram", props={"page": 1, "flow_index": 0, "caption": "The plot.", "crop": crop}))
        return LaTeXProjector(OperatorConfig(op="projector", classname="LaTeXProjector", params={
            "pdf_dir": str(tmp_path), "tex_dir": str(tex_dir)})).project(doc)
    assert "\\includegraphics{../../p.crops/p1-graphic-l8.pdf}" in one("p.crops/p1-graphic-l8.pdf")
    assert "\\includegraphics" not in one("p.crops/missing.pdf")      # a missing file would stop the compile
