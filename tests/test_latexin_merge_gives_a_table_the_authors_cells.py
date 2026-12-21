r"""A table of the PDF reading takes the author's cells from the tabular set in its box (T-0214).

The grid comes from the source (spans from \multicolumn and \multirow, rules dropped, macros expanded); where the
reader measured the same grid each cell keeps its region and takes the author's text; where it measured another one
(a cell split over two rows, a head row read as prose) its cells are given to the author's cell whose text holds them.
"""
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfdrill.latexin import merge, reading  # noqa: E402


def test_the_grid_is_the_authors():
    g = merge.tabular_grid(r"""\begin{tabular}{lcc} % a comment & here
\toprule[1.0pt] \textbf{ Name } & \multicolumn{2}{c}{\myhead} \\ \midrule
a & $x_1$ & \multirow{2}{*}{b} \\[2pt]
c & d & \\ \bottomrule
\end{tabular}""", merge.author_macros(r"\newcommand{\myhead}{Both}", "."))
    cells = {(c["row"], c["col"]): (c["text"], c["row_span"], c["col_span"]) for c in g}
    assert cells[(0, 0)] == (r"\textbf{Name}", 1, 1)
    assert cells[(0, 1)] == ("Both", 1, 2) and "comment" not in str(cells)
    assert cells[(1, 2)] == ("b", 2, 1) and cells[(1, 1)][0] == "$x_1$" and cells[(2, 1)][0] == "d"


def _cell(r, c, text, y):
    return {"cell_row": r, "cell_column": c, "text": text,
            "region": {"top_left_x": 100 + 300 * c, "top_left_y": y, "width": 200, "height": 30}}


def test_a_cell_the_reader_split_is_one_again():
    src = [{"row": 0, "col": 0, "row_span": 1, "col_span": 1, "text": "Method"},
           {"row": 0, "col": 1, "row_span": 1, "col_span": 1, "text": "Score"},
           {"row": 1, "col": 0, "row_span": 1, "col_span": 1, "text": r"\parbox{2cm}{idf \\ sentences}"},
           {"row": 1, "col": 1, "row_span": 1, "col_span": 1, "text": "0.5"},
           {"row": 2, "col": 0, "row_span": 1, "col_span": 1, "text": r"\parbox{2cm}{SBERT \\ sentences}"},
           {"row": 2, "col": 1, "row_span": 1, "col_span": 1, "text": "0.7"}]
    # the head row is prose above the table; each two-line cell is two rows; `sentences` is in two author cells
    mine = [_cell(0, 0, "idf", 100), _cell(0, 1, "0.5", 100), _cell(1, 0, "sentences", 130),
            _cell(2, 0, "SBERT", 160), _cell(2, 1, "0.7", 160), _cell(3, 0, "sentences", 190)]
    out = merge._regrid(src, mine)
    assert out is not None
    region = {c["text"]: r for c, r in out}
    assert region["Method"] is None                                  # kept in the grid, drawn nowhere
    idf = region[r"\parbox{2cm}{idf \\ sentences}"]
    assert (idf["top_left_y"], idf["height"]) == (100, 60)           # its two reader rows, joined
    sbert = region[r"\parbox{2cm}{SBERT \\ sentences}"]
    assert (sbert["top_left_y"], sbert["height"]) == (160, 60)


def test_a_reader_cell_no_author_cell_holds_refuses():
    src = [{"row": 0, "col": 0, "row_span": 1, "col_span": 1, "text": "a"}]
    assert merge._regrid(src, [_cell(0, 0, "a", 100), _cell(1, 0, "zzz", 130)]) is None


@pytest.mark.skipif(not (shutil.which("pdflatex") and shutil.which("gs")), reason="no pdflatex or gs")
def test_a_compiled_table_takes_the_authors_cells(tmp_path):
    pdfreader = pytest.importorskip("pdfreader.docmodel_six")
    src = tmp_path / "src"
    src.mkdir()
    (src / "paper.tex").write_text(r"""\documentclass{article}
\newcommand{\acc}{Accuracy}
\pagestyle{empty}
\begin{document}
Some prose before the table, long enough to be a paragraph of its own on the page.
\begin{center}
\begin{tabular}{|l|r|r|}
\hline
Model & \acc & Recall \\ \hline
Baseline & 71.2 & 64.0 \\ \hline
Ours & 83.5 & 79.9 \\ \hline
\end{tabular}
\end{center}
Some prose after the table closes the page.
\end{document}
""")
    c = reading.compile_source(str(src), str(tmp_path / "build"))
    r = pdfreader.to_lines_json(pdfreader.build(c.pdf))
    if not any(l.get("type") == "table" for l in r["pages"][0]["lines"]):
        pytest.skip("the reader read no table on this page")
    merge.merge(r, reading.to_lines_json(c), open(c.tex).read(), str(Path(c.tex).parent), c.pdf, c.pdf)
    page = r["pages"][0]
    assert page["merge"]["tables"] == 1, page["merge"]
    t = next(l for l in page["lines"] if l.get("type") == "table")
    cells = {(l["cell_row"], l["cell_column"]): l["text"] for l in page["lines"] if l.get("parent_id") == t["id"]}
    assert cells[(0, 1)] == "Accuracy" and cells[(2, 0)] == "Ours" and cells[(2, 2)] == "79.9"
    assert "Accuracy" in t["latex_tabular"] and r"\acc" not in t["latex_tabular"]
