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


def test_each_table_takes_the_caption_of_its_own_float():
    tex = "\n".join([r"\begin{table}",                               # 1
                     r"\begin{minipage}{.5\textwidth}",               # 2
                     r"\caption{Standard evaluation of the methods.}",  # 3
                     r"\begin{tabular}{c}", "a", r"\end{tabular}",    # 4-6
                     r"\end{minipage}\begin{minipage}{.5\textwidth}",  # 7
                     r"\caption{Search-based evaluation of the methods.}",  # 8
                     r"\begin{tabular}{c}", "b", r"\end{tabular}",    # 9-11
                     r"\end{minipage}", r"\end{table}"])
    assert merge._caption_around(tex, 4, 6).startswith("Standard")
    assert merge._caption_around(tex, 9, 11).startswith("Search-based")
    lines = [{"id": "c1", "type": "figure_label", "text": "Table 2: Standard evaluation of the methods."},
             {"id": "c2", "type": "figure_label", "text": "Table 3: Search-based evaluation of the methods."}]
    t = {"id": "t2", "type": "table", "caption_id": "c1"}          # the reader gave it its neighbour's caption
    merge._pick_caption(t, lines, merge._caption_around(tex, 9, 11))
    assert t["caption_id"] == "c2" and t["drill"]["caption_pdf"] == "c1"


def _r(x, y, w, h):
    return {"top_left_x": x, "top_left_y": y, "width": w, "height": h}


def test_the_readers_lines_under_a_merged_cell_leave_the_reading():
    page = {"lines": [
        {"id": "t", "type": "table", "region": _r(0, 0, 500, 100), "drill": {"merged": "latexin table, 1 cells"}},
        {"id": "t-c0-0", "type": "simple_cell", "parent_id": "t", "text": r"\textbf{Params}"},
        {"id": "t-c0-0-l0", "type": "text", "parent_id": "t-c0-0", "text": "Params"},     # the same words again
        {"id": "t-c9-9-l0", "type": "text", "parent_id": "t-c9-9", "text": "(img/s)"},    # its cell was regridded
        {"id": "u", "type": "table", "region": _r(0, 200, 500, 100)},                     # not merged: untouched
        {"id": "u-c0-0", "type": "simple_cell", "parent_id": "u", "text": "x"},
        {"id": "u-c0-0-l0", "type": "text", "parent_id": "u-c0-0", "text": "x"},
        {"id": "p", "type": "text", "parent_id": "col", "text": "Prose."}]}
    assert merge.drop_cell_lines(page) == 2
    assert [l["id"] for l in page["lines"]] == ["t", "t-c0-0", "u", "u-c0-0", "u-c0-0-l0", "p"]
    assert page["lines"][0]["drill"]["cell_lines_dropped"] == 2


def test_words_printed_inside_a_picture_leave_the_prose_and_its_caption_stays():
    tex = "\n".join(["a", r"\includegraphics{fig}", r"\caption{Comparative results of the methods.}", "b"])
    page = {"page_width": 1000, "lines": [
        {"id": "d", "type": "diagram", "region": _r(100, 100, 600, 500)},
        {"id": "w1", "type": "text", "parent_id": "col", "text": "Syntax Error", "region": _r(150, 200, 100, 20)},
        {"id": "w2", "type": "section_header", "parent_id": "col", "text": r"\textbf{Sample B}",
         "region": _r(150, 300, 100, 20)},
        {"id": "c2", "type": "text", "parent_id": "col", "text": "of the methods.", "region": _r(150, 570, 200, 20)},
        {"id": "o", "type": "text", "parent_id": "col", "text": "Prose outside.", "region": _r(150, 700, 300, 20)}]}
    src = {"page_width": 1000, "page_height": 2750, "lines": [
        {"source_line": 2, "region": _r(100, 100, 600, 450)},           # the image's own box
        {"source_line": 3, "region": _r(100, 100, 600, 500)}]}          # the caption's: the whole float
    assert merge.drop_picture_words(page, src, tex) == 2
    assert [l["id"] for l in page["lines"]] == ["d", "c2", "o"]
    assert page["lines"][0]["words_pdf"] == ["Syntax Error", r"\textbf{Sample B}"]


def test_a_caption_broken_over_lines_takes_its_continuation_from_the_authors_caption():
    tex = r"\begin{table}\caption{Ablation of pre-training with text-image pairs. The \textbf{Pre} column says so.}"
    page = {"lines": [
        {"id": "c", "type": "figure_label", "parent_id": "col0", "text": "Table 6: Ablation of pre-training with text-"},
        {"id": "x", "type": "text", "parent_id": "col1", "text": "Another column's line."},
        {"id": "c2", "type": "text", "parent_id": "col0", "text": "image pairs. The Pre column says so."},
        {"id": "p", "type": "text", "parent_id": "col0", "text": "Prose that follows."}]}
    assert merge.join_caption_lines(page, tex) == 1
    assert [l["id"] for l in page["lines"]] == ["c", "x", "p"]
    assert page["lines"][0]["text"] == "Table 6: Ablation of pre-training with text-image pairs. The Pre column says so."


def test_a_table_row_the_reader_read_as_text_goes_back_into_the_table():
    page = {"lines": [
        {"id": "t", "type": "table", "region": _r(100, 100, 800, 200), "drill": {"merged": "latexin table, regridded"}},
        {"id": "t-a", "type": "simple_cell", "parent_id": "t", "cell_row": 5, "cell_column": 0, "text": "Net-B"},
        {"id": "t-b", "type": "simple_cell", "parent_id": "t", "cell_row": 5, "cell_column": 1, "text": r"\textbf{0.915}"},
        {"id": "r", "type": "text", "parent_id": "col", "text": r"Net-B \textbf{0.915}", "region": _r(110, 305, 500, 28)},
        {"id": "p", "type": "text", "parent_id": "col", "text": "Net-B 0.915 again", "region": _r(110, 600, 500, 28)}]}
    assert merge.drop_row_copies(page) == 1
    assert [l["id"] for l in page["lines"]] == ["t", "t-a", "t-b", "p"]
    assert page["lines"][0]["region"]["height"] == 233


def test_a_picture_names_the_caption_of_the_float_its_image_stands_in():
    tex = "\n".join([r"\begin{figure}", r"\includegraphics{fig}",
                     r"\caption{Comparative visualization of the results.}", r"\end{figure}"])
    page = {"page_width": 1000, "lines": [
        {"id": "d", "type": "diagram", "region": _r(100, 100, 600, 400)},
        {"id": "w", "type": "text", "parent_id": "col0", "text": "Words between."},
        {"id": "c", "type": "figure_label", "parent_id": "col1", "text": "Figure 5: Comparative visualization of the results."}]}
    src = {"page_width": 1000, "lines": [{"source_line": 2, "region": _r(100, 100, 600, 400)}]}
    assert merge.name_picture_captions(page, src, tex) == 1
    assert page["lines"][0]["caption_id"] == "c"


def test_a_subfigure_caption_under_a_plot_stays_prose():
    tex = "\n".join([r"\begin{figure}",                                          # 1
                     r"\begin{subfigure}{.45\linewidth}\includegraphics{npmi}",   # 2
                     r"\subcaption{20NG-NPMI.}\end{subfigure}",                   # 3
                     r"\begin{subfigure}{.45\linewidth}\includegraphics{div}",    # 4
                     r"\subcaption{20NG-Diversity.}\end{subfigure}",              # 5
                     r"\end{figure}"])
    page = {"page_width": 1000, "lines": [
        {"id": "d", "type": "diagram", "region": _r(100, 100, 800, 330)},   # the reader's region: plots AND sub-captions
        {"id": "s1", "type": "text", "parent_id": "col", "text": "(a) 20NG-NPMI.", "region": _r(150, 400, 150, 20)},
        {"id": "s2", "type": "text", "parent_id": "col", "text": "(b) 20NG-Diversity.", "region": _r(550, 400, 200, 20)},
        {"id": "w", "type": "text", "parent_id": "col", "text": "NPMI axis", "region": _r(150, 200, 100, 20)}]}
    src = {"page_width": 1000, "lines": [
        {"source_line": 2, "region": _r(100, 100, 380, 280)},              # the plots' own boxes
        {"source_line": 3, "region": _r(100, 395, 380, 30)},
        {"source_line": 4, "region": _r(520, 100, 380, 280)},
        {"source_line": 5, "region": _r(520, 395, 380, 30)}]}
    assert merge.drop_picture_words(page, src, tex) == 1             # the word drawn in the plot, only
    assert [l["id"] for l in page["lines"]] == ["d", "s1", "s2"]
    assert page["lines"][0]["words_pdf"] == ["NPMI axis"]
